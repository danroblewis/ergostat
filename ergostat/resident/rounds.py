"""A resident of many sessions (``sessions:`` with ``by`` other than ``one``; docs/proposals/re-entrant-residents.md
4): each run of its block is a **round**. Its items are shared out between sessions (``assign.py``), and every session
with news takes a turn, one after another, each given only the items it holds (``batch.compose_session``).

Each session's own state lives on its own item (``session/NAME-SLOT-<sid8>``), written only by its own turns, which
never overlap: what it holds (``holds``, a relation) and ever held (``held``), its ``seq`` (the record's seq at its
last turn: its "since"), ``unhandled``, ``waiting``, ``said_of`` (what it last said of each item; ``said`` is its end's last words), ``marks`` (how each
newly given item came to it), its handoff ``note`` and ``failures`` in a row. The resident's object keeps only the
block's sums, ``live`` and ``seats_waiting``.

- **Processes.** A session's process (``claude -p``, streaming) is opened at its first turn (``--session-id``) and
  again after it was closed (``--resume``); a process idle past ``warm`` is closed by a timer every ``TICK`` seconds; at
  most ``most`` are open at once (the least recently used idle one is closed first).
- **Money.** Before each turn the run's own ledger (costs/budget.py, T1) is asked whether that session's last turn
  cost (none yet: the block's median turn) still fits the run's reserve; a turn that does not fit is **put off**: not
  taken, first next round. After it, its real cost is settled in the same ledger. An estimate: a round may pass its
  reserve by at most one turn's cost.
- **Time.** Each turn is given an equal share of what remains of the block's ``timeout``.
- **Acting.** Each session has its own sandbox file listing what it holds; the actions server refuses an action
  naming an item of the resident's projection it does not hold (``actions/server.py``)."""

from __future__ import annotations

import json
import statistics
from concurrent.futures import ThreadPoolExecutor
import time
import uuid
from dataclasses import dataclass, field

from . import ASKED, RESIDENT, TURN, TURNED, item_of
from . import assign as asg
from . import batch as bt

SESSION_TURNED = "session.turned"        # a session's turn ended: its own state (no move: it stays running)
SESSION_HANDOFF = "session.handoff"      # it wrote its state for its successor
HOLD_ASSIGNED = "hold.assigned"          # an item given to a holder (the whole holds and held lists)
HOLD_RELEASED = "hold.released"          # an item let go, and why (left, rekeyed, failed, handed off)
WAITING = f"{RESIDENT}.waiting"          # an item waits for a session, and why
SHARED = f"{RESIDENT}.shared"            # after a share-out: sessions holding items, items waiting, turns put off
TICK = 5.0                               # seconds between looks for warm processes to close and idle sessions to end
LEAST_TURN = 30.0                        # seconds a turn is given, at least, of what remains of the round's timeout

PROTOCOL_MANY = """
You are one of several sessions of {name}: the {slot} session. You hold only the items listed in each turn; another
session of {name} holds the rest, and acting on them is refused.
"""
PROTOCOL_MEMBERS = """Each item may come with its members ("with"): they are another role's work. Read their state and
results; act on them only through your valves.
"""


@dataclass
class Lane:
    """One session's process, while this wrapper has it: open, warm or closed."""
    item: str
    sid: str
    slot: str
    key: str
    claude: object = None
    kept: object = None
    base: float = 0.0                    # what its process reported spent so far (its running total)
    usage: object = None
    last_used: float = 0.0
    turns_here: int = 0
    busy: bool = False
    opened: bool = False                 # its conversation exists (a later process resumes it)
    extra: dict = field(default_factory=dict)


class Rounds:
    """The many-sessions half of the Wrapper (wrapper.py mixes it in)."""

    # ---- the holders, read from the record

    def holders(self) -> list[asg.Holder]:
        from ..spec import items as its
        from ..spec.ir import SESSION
        _, _, got = its.in_states(self.p.events, self.spec, SESSION, None, where={"role": self.name}, items=True)
        out = []
        for it in got:
            f = it.fields
            if not f.get("slot") or f.get("role") != self.name:
                continue
            state = it.state if it.state in ("running", "ran", "failed") else "failed"
            out.append(asg.Holder(it.id, str(f.get("key") or ""), str(f["slot"]), state,
                                  list(f.get("holds") or []), list(f.get("held") or []),
                                  float(f.get("since") or it.entered or 0), int(f.get("failures") or 0)))
        return out

    def fields_of(self, item: str) -> dict:
        from ..spec import items as its
        it = its.one(self.p.events, self.spec, item)
        return dict(it.fields) if it is not None else {}

    def items_now(self, b) -> list[tuple[str, str]]:
        from ..spec import items as its
        r = b.resident
        _, _, got = its.in_states(self.p.events, self.spec, r.projection, list(r.states) or None, items=True)
        got = sorted(got, key=lambda i: (i.entered or 0, i.id))
        if r.projection == "ergostat.goal":            # (spec.modelitems.GOAL)
            got = [i for i in got if self.delayed(i.id.split("/", 1)[1])]
        return [(i.id, asg.key_of(r.by, i.id, i.fields)) for i in got]

    def delayed(self, goal: str) -> bool:
        """A goal off past its on-delay this spell: its ``goal.delayed`` (state.record_delays, once a spell, about the
        ``loop.off`` that began it) newer than its last ``loop.holding``. A goal only briefly off (a correcting goal
        not yet past its on-delay) is never taken; one that comes back on leaves the states and is let go."""
        ev = self.p.events
        late = ev.query(n=1, item=goal, type="goal.delayed")
        if not late:
            return False
        back = ev.query(n=1, item=goal, type="loop.holding")
        return not back or (late[-1].get("seq") or 0) > (back[-1].get("seq") or 0)

    # ---- a share-out, as events on each holder's item

    def ev(self, type: str, item: str, data: dict, run: str | None) -> dict:
        return self.p.events.add(type, item=item, source="ergostat", causedby=run, data=data)

    def share_out(self, b, run: str | None, env: dict | None = None) -> list[dict]:
        """Share the block's items out now: its moves recorded. Returns the moves."""
        r = b.resident
        now = self.now()
        holders = self.holders()
        moves, after = asg.share(self.items_now(b), holders, asg.rules_of(r), now, fresh=self.lost)
        if not moves:
            return []
        state = {h.id: {"holds": list(h.holds), "held": list(h.held), "key": h.key, "slot": h.slot,
                        "marks": None} for h in holders}
        ids: dict[str, str] = {}
        waiting: list[dict] = []
        for m in moves:
            do = m["do"]
            if do == "start":
                item = self.open_session(b, m["key"], m["slot"], run, env)
                ids[m["holder"]] = item
                state[item] = {"holds": [], "held": [], "key": m["key"], "slot": m["slot"], "marks": {}}
                continue
            if do == "wait":
                waiting.append({"item": m["item"], "key": m["key"], "why": m["why"]})
                continue
            hid = ids.get(m.get("holder"), m.get("holder"))
            st = state.setdefault(hid, {"holds": [], "held": [], "key": m.get("key", ""), "slot": "", "marks": None})
            if st["marks"] is None:
                got = self.fields_of(hid).get("marks")
                st["marks"] = dict(got) if isinstance(got, dict) else {}
            if do == "again":
                self.again(b, hid, run, env)
            elif do == "assign":
                st["holds"].append(m["item"])
                if m["item"] not in st["held"]:
                    st["held"].append(m["item"])
                st["marks"][m["item"]] = {"mark": m["mark"], **({"from": m["from"]} if m.get("from") else {})}
                self.ev(HOLD_ASSIGNED, hid, {"last_move": took_words(m), "holds": list(st["holds"]),
                                             "held": list(st["held"]), "marks": dict(st["marks"]), "since": now}, run)
            elif do == "release":
                if m["item"] in st["holds"]:
                    st["holds"].remove(m["item"])
                st["marks"].pop(m["item"], None)
                self.ev(HOLD_RELEASED, hid, {"last_move": let_go_words(m["item"], m["why"]), "holds": list(st["holds"]),
                                             "held": list(st["held"]), "marks": dict(st["marks"]), "since": now}, run)
            elif do == "fail":
                self.close_session(hid, "session.failed", m["why"], run)
            elif do == "end":
                self.close_session(hid, "session.ran", m["why"], run)
        self.said_shared(b, after, waiting, run)
        return moves

    def said_shared(self, b, after: list, waiting: list[dict], run: str | None) -> None:
        """The resident's object: how many sessions hold items, which items wait for one (each said once as it
        starts waiting)."""
        before = self.fields_of(item_of(self.name))
        was = {w.get("item") for w in before.get("seats_waiting") or [] if isinstance(w, dict)}
        for w in waiting:
            if w["item"] not in was:
                self.add(WAITING, {"waits": w["item"], "key": w["key"], "why": w["why"]}, causedby=run)
        live = sum(1 for h in after if h.state == "running" and h.holds)
        if live != before.get("live") or [w["item"] for w in waiting] != [w.get("item") for w in
                                                                           before.get("seats_waiting") or []]:
            self.add(SHARED, {"live": live, "seats_waiting": waiting}, causedby=run)

    # ---- sessions: opened, taken up again, closed

    def env_for(self, env: dict | None) -> tuple[list, dict, str]:
        from ..session import claude_command
        cmd, cenv = claude_command(self.p.dir)
        cenv = {k: v for k, v in cenv.items() if k not in ("ERGOSTAT_RUN", "ERGOSTAT_ITEM", "ERGOSTAT_LEASE",
                                                          "ERGOSTAT_EVENT", "ERGOSTAT_MAX_COST", "ERGOSTAT_JOURNAL")}
        return cmd, cenv, str(self.spec.root)

    def open_session(self, b, key: str, slot: str, run: str | None, env: dict | None) -> str:
        """A new session for ``key``: its item and its first event (no process yet: opened at its first turn)."""
        from .. import sessionlog
        sid = str(uuid.uuid4())
        item = f"session/{self.name}-{slot}-{sid[:8]}"
        _, cenv, cwd = self.env_for(env)
        kept = sessionlog.Kept(self.p, item, self.name, model=self.model_of(b), run=run, block=self.name, cwd=cwd,
                               env=cenv, sid=sid)
        kept.started(resident=self.name, how="fresh", key=key, slot=slot, by=b.resident.by, holds=[], held=[],
                     since=self.now(), failures=0, opened=False, turns=0, cost_usd=0.0)
        self.lanes[item] = Lane(item, sid, slot, key, kept=kept)
        return item

    def again(self, b, item: str, run: str | None, env: dict | None) -> None:
        """An ended session taken up again (re-entry): running again, its conversation resumed at its next turn."""
        from .. import sessionlog
        f = self.fields_of(item)
        sid = str(f.get("session_id") or uuid.uuid4())
        _, cenv, cwd = self.env_for(env)
        kept = sessionlog.Kept(self.p, item, self.name, model=self.model_of(b), run=run, block=self.name, cwd=cwd,
                               env=cenv, sid=sid, keep=True)
        kept.started(resident=self.name, how="again", since=self.now(), failures=0)
        self.lanes[item] = Lane(item, sid, str(f.get("slot") or ""), str(f.get("key") or ""), kept=kept,
                                opened=bool(f.get("opened")))

    def close_session(self, item: str, type: str, why: str, run: str | None) -> None:
        """A session ended (``session.ran``: idle, handed off) or given up on (``session.failed``): its process
        closed, the last of its transcript copied, its end recorded with why."""
        lane = self.lanes.pop(item, None)
        if lane is not None:
            if lane.claude is not None:
                lane.claude.close()
            if lane.kept is not None and lane.kept._stop is not None:
                lane.kept._stop()
                lane.kept._stop = None
        f = self.fields_of(item)
        self.ev(type, item, {"why": why, "said": f"ended: {why}", "error": type == "session.failed",
                             "turns": int(f.get("turns") or 0), "cost_usd": float(f.get("cost_usd") or 0.0)}, run)

    def stop_sessions(self, why: str) -> None:
        """Ergostat stopping (its wrapper closing): each live session ended, still holding its items, so none reads
        "running" while nothing runs it; the first round after a start takes each up again with them
        (``assign.share``)."""
        try:
            b = self.block()
        except RuntimeError:
            return
        if getattr(b, "resident", None) is None or not b.resident.many:
            return
        got = self.lock.acquire(timeout=10)
        try:
            for h in self.holders():
                if h.state == "running":
                    self.close_session(h.id, "session.ran", "ergostat stopped", None)
        finally:
            if got:
                self.lock.release()

    def lane_of(self, b, item: str, f: dict) -> Lane:
        lane = self.lanes.get(item)
        if lane is None:                                 # (a wrapper started again: its sessions are in the record)
            lane = Lane(item, str(f.get("session_id") or uuid.uuid4()), str(f.get("slot") or ""),
                        str(f.get("key") or ""), opened=bool(f.get("opened")))
            self.lanes[item] = lane
        return lane

    def open_process(self, b, lane: Lane, f: dict, cfg: dict | None, run: str) -> None:
        from .. import sessionlog
        from ..costs import ai as costs_ai
        from .wrapper import RESUMED_NOTE, Claude, log
        cmd, cenv, cwd = self.env_for(None)
        cwd = (cfg or {}).get("workdir") or cwd
        self.most_open(b)
        model = self.model_of(b)
        args = [*cmd, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
                "--model", model]
        args += ["--resume", lane.sid] if lane.opened else ["--session-id", lane.sid]
        note = f.get("note") if not lane.opened else None
        prompt = self.system_prompt(b, None) + PROTOCOL_MANY.format(name=self.name, slot=lane.slot) + \
            (PROTOCOL_MEMBERS if b.resident.with_ else "") + (RESUMED_NOTE.format(note=note) if note else "")
        args += ["--append-system-prompt", prompt]
        if cfg:
            from ..actions import sandbox as sb
            args += sb.flags(cfg, lane.item)
            cenv.update(sb.env(cfg))
            cenv["ERGOSTAT_SANDBOX"] = cfg["file"]
        cenv["ERGOSTAT_SESSION"] = lane.item
        cenv["ERGOSTAT_SESSION_ROLE"] = self.name
        if lane.kept is None:
            lane.kept = sessionlog.Kept(self.p, lane.item, self.name, model=model, run=run, block=self.name, cwd=cwd,
                                        env=cenv, sid=lane.sid, keep=True)
            lane.kept._stop = lane.kept.copy.follow()
        lane.base, lane.turns_here = 0.0, 0
        lane.usage = costs_ai.Usage(model)
        log(f"session {lane.item} ({'resume' if lane.opened else 'new'}) in {cwd}")
        lane.claude = Claude(args, cenv, cwd, model=model)
        self.processes_seen = max(self.processes_seen, self.open_count())

    def processes(self) -> dict:
        """Each session's process now, for the live file's *Now* line: its key's name → session, busy, ready or
        closed, and since when."""
        return {x.slot: {"session": x.item, "state": "busy" if x.busy else "ready" if x.claude is not None
                         else "closed", "since": x.last_used} for x in self.lanes.values()}

    def open_count(self) -> int:
        return sum(1 for x in self.lanes.values() if x.claude is not None and x.claude.alive())

    def most_open(self, b) -> None:
        """At most ``most`` processes open: the least recently used idle one closed first."""
        while self.open_count() >= b.resident.most:
            idle = sorted((x for x in self.lanes.values() if x.claude is not None and not x.busy),
                          key=lambda x: x.last_used)
            if not idle:
                return
            self.close_process(idle[0])

    def close_process(self, lane: Lane) -> None:
        """Its process closed; the session stays (its next turn resumes it)."""
        if lane.claude is not None:
            lane.claude.close()
        lane.claude = None

    def tick(self) -> None:
        """Every TICK seconds: processes idle past ``warm`` closed; sessions holding nothing past ``idle`` ended."""
        try:
            b = self.block()
        except RuntimeError:
            return
        r = b.resident
        if not r.many or not self.lock.acquire(blocking=False):
            return
        try:
            now = self.now()
            closed = False
            for lane in list(self.lanes.values()):
                if lane.claude is not None and not lane.busy and now - lane.last_used >= r.warm:
                    self.close_process(lane)
                    closed = True
            if closed:
                self.live(self.live_now.get("state") or "ready", sessions=self.processes())
            if r.idle is not None:
                for h in self.holders():
                    if h.state == "running" and not h.holds and now - h.since >= r.idle:
                        self.close_session(h.id, "session.ran", "idle", None)
        finally:
            self.lock.release()

    def sandbox_of(self, env: dict, lane: Lane, holds: list) -> dict | None:
        """This turn's sandbox copied to the session's own file, with what it holds (the actions server refuses an
        item of the resident's projection it does not hold)."""
        f = env.get("ERGOSTAT_SANDBOX")
        from pathlib import Path
        if not f or not Path(f).is_file():
            return None
        import os
        from ..actions import sandbox as sb
        b = self.block()
        cfg = {**sb.load(f), "resident": self.name, "holder": lane.item, "holds": list(holds),
               "projection": b.resident.projection}
        stable = self.p.dir / "sandbox" / f"resident-{self.name}-{lane.slot}.json"
        stable.parent.mkdir(parents=True, exist_ok=True)
        tmp = stable.with_suffix(".tmp")
        tmp.write_text(json.dumps(cfg, indent=1))
        os.replace(tmp, stable)
        return {**cfg, "file": str(stable)}

    # ---- a round

    def messages_for(self, msgs: list[dict], live: list[asg.Holder]) -> dict[str, list[dict]]:
        """The owner's messages shared out: one about a session, or an item a session holds, to that session; one
        about the block, to every live session holding items (the first to answer answers it)."""
        out: dict[str, list[dict]] = {}
        holding = [h for h in live if h.holds] or live[:1]
        for m in msgs:
            to = [h for h in live if h.id in (m.get("sessions") or []) or h.id in (m.get("about") or [])]
            if not to:
                named = set(m.get("items") or []) | set(m.get("about") or [])
                to = [h for h in live if named & set(h.holds)]
            for h in to or holding:
                out.setdefault(h.id, []).append(m)
        return out

    def take_up_for(self, b, run: str, env: dict, msgs: list[dict], live: list[asg.Holder]) -> list[asg.Holder]:
        """The owner's words never wait for work to arrive. A message about a session that ended takes that session
        up again (its conversation resumed); one that no running session would get (about the block, or an item no
        session holds, while none runs) takes up the session that ended last (within ``keep``), else opens one
        (``owner``) for it. Returns the running sessions after."""
        hs = self.holders()
        ids = {h.id for h in live}
        named_ended: list[str] = []
        need_one = False
        for m in msgs:
            named = set(m.get("sessions") or []) | set(m.get("about") or [])
            if named & ids:
                continue
            ended = [h for h in hs if h.id in named and h.state != "running" and h.id not in self.lost]
            if ended:
                named_ended.append(ended[0].id)
            elif not live:
                need_one = True
        took = False
        for hid in dict.fromkeys(named_ended):
            self.again(b, hid, run, env)
            took = True
        if need_one and not took:
            now = self.now()
            keep = b.resident.keep
            ended = sorted((h for h in hs if h.state != "running" and h.id not in self.lost
                            and (keep is None or now - h.since <= keep)), key=lambda h: -h.since)
            if ended:
                self.again(b, ended[0].id, run, env)
            else:
                self.open_session(b, "owner", "owner", run, env)
            took = True
        return [h for h in self.holders() if h.state == "running"] if took else live

    def estimate(self, f: dict) -> float:
        """What a session's next turn may cost: its last turn's, else the block's median turn (0 with none)."""
        if isinstance(f.get("last_cost"), (int, float)):
            return float(f["last_cost"])
        got = [float((e.get("data") or {}).get("cost_usd") or 0) for e in      # (a turn stopped at its cap: not
               self.p.events.query(n=20, item=item_of(self.name), type=TURNED)  # what a turn costs, but its cap)
               if not (e.get("data") or {}).get("stopped")]
        return statistics.median(got) if got else 0.0

    def round(self, run: str, ctx: dict, env: dict) -> int:
        """A round: the items shared out, then each session with news takes its turn; then what those turns finished
        is let go at once (a resolved ticket held no longer) and, when that gave items out (one that waited for a
        session), the sessions given them take their turns in a second pass of the same round, and what that pass
        finished is let go before the round ends too."""
        b = self.block()
        began = self.now()
        code, done = self.one_pass(b, run, ctx, env, began, share=True)
        if done and not self.cancel.is_set():
            with self.lock:
                moves = self.share_out(b, run, env)
            if any(m["do"] == "assign" for m in moves):
                got, more = self.one_pass(b, run, {**ctx, "messages": [], "trigger": "items given out this round"},
                                          env, began, share=False)
                code = code or got
                if more and not self.cancel.is_set():
                    with self.lock:                 # (what the second pass finished let go too, not at the next round)
                        self.share_out(b, run, env)
        if done:
            self.last_end = time.time()                 # (the gap is wall time, as built)
        return code

    def one_pass(self, b, run: str, ctx: dict, env: dict, began: float, share: bool) -> tuple[int, int]:
        """Each session with news takes a turn, one after another. Returns (code, turns taken)."""
        from .wrapper import say
        r = b.resident
        with self.lock:
            if share:
                self.share_out(b, run, env)
            live = [h for h in self.holders() if h.state == "running"]
            if ctx.get("messages"):
                live = self.take_up_for(b, run, env, list(ctx["messages"]), live)
            msgs = self.messages_for(list(ctx.get("messages") or []), live)
            todo = []
            for h in live:
                f = self.fields_of(h.id)
                given = {**ctx, "messages": msgs.get(h.id, [])}
                batch = bt.compose(self.p, b, given, f, holds=list(h.holds), session=h.id)
                put = h.id in self.put_off
                if not (batch.news or put or (batch.why in ("heartbeat", "schedule") and batch.items)):
                    continue
                todo.append((h, f, batch))
        if not todo:
            if share:
                say(decision="no turn: no session has anything new",
                    why=f"woken by {ctx.get('trigger') or 'its schedule'}", run=run)
            return 0, 0
        share = max(2, r.turns_an_hour // max(1, r.most))
        hour = began - 3600

        def order(x):
            h, f, batch = x
            spent = sum(1 for t in self.recent_slot.get(h.slot, []) if t >= hour)
            oldest = min([e["time"] for i in batch.items for e in i["new"]] +
                         [e["time"] for i in batch.items for m in i.get("members") or [] for e in m["new"]] +
                         [began], default=began)
            return (h.id not in self.put_off, not batch.messages, spent > share, oldest)
        todo.sort(key=order)
        code, done = 0, 0
        put_off: list[dict] = []
        at_once = max(1, min(r.at_once, r.most))
        n = 0
        while n < len(todo):
            # (with at-once: N, up to N sessions take their turns together, each its own process; else one after
            # another, as built. Each is let through the breaker and the run's reserve before any of them starts.)
            go: list[tuple] = []
            while n < len(todo) and len(go) < at_once:
                h, f, batch = todo[n]
                if self.cancel.is_set():
                    put_off += [{"session": x[0].id, "slot": x[0].slot, "why": "the run was cancelled"} for x in todo[n:]]
                    n = len(todo)
                    break
                n += 1
                if done and self.left_before_turn(b, run, env, h):
                    continue
                now = self.now()
                while self.recent and self.recent[0] < now - 3600:
                    self.recent.popleft()
                if len(self.recent) + len(go) >= r.turns_an_hour:
                    say(decision=f"no turn for the {h.slot} session: {len(self.recent)} turns in the last hour "
                                 f"(turns-an-hour: {r.turns_an_hour})", why="its breaker", run=run)
                    put_off.append({"session": h.id, "slot": h.slot, "why": f"turns-an-hour: {r.turns_an_hour}"})
                    continue
                try:
                    # (side by side: each its share of what is left, so the next one finds the rest)
                    room = min(at_once - len(go), len(todo) - n + 1)
                    entry = self.reserve(env, run, self.estimate(f), split=max(1, room))
                    entry = (entry, self.cap_of(b, h.key, entry))
                except _PutOff as e:
                    say(decision=f"the {h.slot} session's turn put off: {e}", why="the run's reserve (T1)", run=run)
                    put_off.append({"session": h.id, "slot": h.slot, "why": str(e)})
                    continue
                go.append((h, f, batch, entry))
            if not go:
                continue
            left = (b.timeout or 3600.0) - (self.now() - began)
            share_t = max(LEAST_TURN, left / max(1, -(-(len(todo) - n + len(go)) // at_once)))
            if len(go) == 1:
                got = [self.turn_of(b, run, go[0][0], go[0][1], go[0][2], env, share_t, began, go[0][3][1])]
            else:
                with ThreadPoolExecutor(max_workers=len(go), thread_name_prefix=f"turn-{self.name}") as ex:
                    futs = [ex.submit(self.turn_of, b, run, h, f, batch, env, share_t, began, entry[1])
                            for h, f, batch, entry in go]
                    got = [fu.result() for fu in futs]
            for (_, _, _, entry), (c, cost) in zip(go, got):
                self.settle(env, run, entry[0][0] if entry[0] else None, cost)
                done += 1
                code = code or c
        self.put_off = {x["session"] for x in put_off}
        if put_off or self.fields_of(item_of(self.name)).get("put_off"):
            self.add(SHARED, {"put_off": put_off}, causedby=run)
        return code, done

    def left_before_turn(self, b, run: str, env: dict, h: asg.Holder) -> bool:
        """After another session's turn this pass: what ``h`` holds shared out again, so an item that left the block's
        states while it waited (a goal back on before its turn, a ticket another turn resolved) is let go now, and a
        session left holding nothing takes no turn."""
        from .wrapper import say
        if not h.holds:
            return False
        with self.lock:
            self.share_out(b, run, env)
            now = next((x for x in self.holders() if x.id == h.id), None)
        if now is not None and now.state == "running" and now.holds:
            return False
        say(decision=f"no turn for the {h.slot} session: {', '.join(h.holds)} left its states before its turn (let go)",
            why="what it held left before its turn", run=run)
        return True

    def cap_of(self, b, key, entry) -> float | None:
        """A turn's cap (costs/spend.py): its share of the run's reserve (``entry``'s, the backstop), and its line's
        learned cap when ``budget.feedback`` is on."""
        from ..costs import spend
        return spend.turn_cap(self.p, self.spec, self.name, spend.line_of(b, key), entry[1] if entry else None)

    def reserve(self, env: dict, run: str, estimate: float, split: int = 1):
        """The run's ledger asked whether a turn costing about ``estimate`` fits: its entry and its share, ``(id,
        left)``, or None (no budget). ``split``: the turns about to start together with it, this one included (its
        share of what is left)."""
        from ..costs import budget
        raw = (env or {}).get("ERGOSTAT_MAX_COST")
        if raw is None or not run:
            return None
        try:
            most = budget.cap(raw)
            i, left = budget.take(self.p.dir, run, most, split)
        except budget.Refused as e:
            raise _PutOff(f"{e}") from None
        if left < estimate:
            budget.settle(self.p.dir, run, i, 0.0)
            raise _PutOff(f"the run's reserve, ${most:.2f}, is spent (${left:.2f} left, about ${estimate:.2f} a turn)")
        return i, left

    def settle(self, env: dict, run: str, entry, cost) -> None:
        if entry is None:
            return
        from ..costs import budget
        budget.settle(self.p.dir, run, entry, cost if cost is not None else None)

    def turn_of(self, b, run: str, h: asg.Holder, f: dict, batch, env: dict, timeout: float,
                began: float, cap: float | None = None) -> tuple[int, float | None]:
        """One session's turn: its process opened (or resumed), its batch sent, its reply read, metered and stopped
        at ``cap`` dollars (costs/meter.py). Returns (code, cost): a turn stopped at its cap is not a failure."""
        from .wrapper import INTERRUPT_GRACE, log, say
        lane = self.lane_of(b, h.id, f)
        cfg = self.sandbox_of(env, lane, h.holds)
        info_ids = set()
        if batch.messages:                               # (answered already by a session before it this round)
            from ..messages import record
            keep, info = [], []
            for m in batch.messages:
                got = record.get(self.p, m.get("id") or "") or {}
                if got.get("state") == "answered":
                    by = ((got.get("answers") or {}) if isinstance(got.get("answers"), dict) else {}).get("session")
                    info.append({**m, "answered_by": by})
                    info_ids.add(m.get("id"))
                else:
                    keep.append(m)
            batch.messages, batch.info = keep, info
        text = lane.extra.pop("stop_note", "") + bt.text(batch, self.name, self.p)
        news = [e["time"] for i in batch.items for e in i["new"]] + \
            [e["time"] for i in batch.items for m in i.get("members") or [] for e in m["new"]]
        start = self.now()
        waited = round(max(0.0, start - min(news)) if news else 0.0, 1)
        self.add(TURN, {"run": run, "session": h.id, "key": h.slot, "items": [i["id"] for i in batch.items],
                        "waited": waited, "started": start, "turn": int(f.get("turns") or 0) + 1}, causedby=run)
        lane.busy = True
        self.live("busy", run=run, since=time.time(), batch=batch.summary(), turn=batch.turn, session=h.id,
                  sessions=self.processes())
        res = None
        try:
            for attempt in (0, 1):
                if lane.claude is None or not lane.claude.alive():
                    self.open_process(b, lane, f, cfg, run)
                res = lane.claude.turn(text, self.cancel, timeout, cap=cap)
                if res is not None or self.cancel.is_set() or lane.turns_here or attempt or not lane.opened \
                        or lane.claude.stopped is not None:
                    break
                why = " | ".join(list(lane.claude.err)[-3:]) or "it ended before its first answer"
                log(f"session {lane.item} could not be taken up ({why}): its conversation starts afresh")
                self.close_process(lane)
                lane.sid, lane.opened = str(uuid.uuid4()), False
                f = {**f, "note": (f.get("note") or "") + "\n(Your earlier conversation could not be taken up.)"}
                self.ev("session.started", lane.item, {"how": "fresh", "session_id": lane.sid, "opened": False,
                                                       "why": f"its conversation could not be taken up: {why}"[:300]},
                        run)
                lane.kept = None
        finally:
            lane.busy = False
            lane.last_used = self.now()
        ended = self.now()
        if res is None:
            c = lane.claude
            stopped = c.stopped if c is not None else None
            metered = c.meter.usd() if c is not None else None
            why = (f"stopped at its cost cap, {stopped['cap']:.2f} USD (killed: no result {INTERRUPT_GRACE:g} s after "
                   f"its interrupt)" if stopped else "cancelled" if self.cancel.is_set() else
                   ("its process ended: " + " | ".join(list(c.err)[-3:]) if c else "its process ended"))
            if c is not None:
                c.kill()
            lane.claude = None
            fails = int(f.get("failures") or 0) + (0 if self.cancel.is_set() or stopped else 1)
            self.ev(SESSION_TURNED, h.id, {"run": run, "failures": fails, "error": None if stopped else why[:500],
                                           "session_id": lane.sid, **({"stopped": "cap", "opened": True}
                                                                      if stopped else {})}, run)
            self.forward_dead(run, lane.sid, metered, lane.usage, bool(stopped))
            if stopped:                                    # (its conversation exists: the next process resumes it)
                lane.opened = True
            line = spend_line(b, h.key)
            self.add(TURNED, {"run": run, "session": h.id, "key": h.slot, "turns": 1, "cost_usd": round(metered or 0.0, 6),
                              **({"estimated": True} if metered is not None else {"cost_unknown": True}),
                              **({"error": why[:500]} if not stopped else
                                 {"stopped": "cap", "cap": stopped["cap"], "said": why}),
                              "line": line, "waited": waited, "started": start, "ended": ended,
                              "items": [i["id"] for i in batch.items]}, causedby=run)
            self.measure(b, line, h.id, c, metered, len(batch.items), "cap" if stopped else None, ended)
            if stopped:
                lane.extra["stop_note"] = stop_note(stopped)
                self.live("ready", why_not=why[:300])
                return 0, metered
            self.live("ready", why_not=why[:300])
            return 1, metered
        lane.turns_here += 1
        if not lane.opened:
            lane.opened = True
        return self.turned(b, run, h, f, batch, lane, res, waited, start, ended, info_ids)

    def turned(self, b, run, h, f, batch, lane: Lane, res: dict, waited, start, ended, info_ids) -> tuple[int, float]:
        from ..spec import items as its
        from .wrapper import translate
        model = self.model_of(b)
        ids = {i["id"] for i in batch.items}
        lines, statuses, asks = translate(str(res.get("result") or ""), ids, h.id, model)
        if info_ids:                                     # (an answer to a message another session answered: kept as said)
            kept = []
            for x in lines:
                try:
                    o = json.loads(x) if x.strip().startswith("{") else None
                except ValueError:
                    o = None
                a = (o or {}).get("answer") if isinstance(o, dict) else None
                if isinstance(a, dict) and a.get("message") in info_ids:
                    kept.append(json.dumps({"decision": f"on {a.get('message')} (answered already): "
                                                        f"{str(a.get('says') or '')[:400]}", "why": "for its information"}))
                else:
                    kept.append(x)
            lines = kept
        cost = self.forward_lane(run, lane, res, "\n".join(lines))
        stopped = lane.claude.stopped if res.get("_stopped") and lane.claude is not None else None
        metered = lane.claude.meter.usd() if lane.claude is not None else None
        if cost is None:
            cost = metered
        if stopped:
            lane.extra["stop_note"] = stop_note(stopped)
        from . import inbox as ask_inbox
        again = []
        for a, was in ask_inbox.sort(self.p, self.spec, b, asks):
            if was:                                  # (the same question waits already: linked to it, never again)
                again.append(was)
                continue
            self.add(ASKED, {"ask": f"q-{uuid.uuid4().hex[:8]}", "item": a.get("item"), "question": a["question"],
                             "run": run, "turn": batch.turn, "session": h.id}, causedby=run)
        r = b.resident
        unhandled = f.get("unhandled") if isinstance(f.get("unhandled"), dict) else {}
        said = dict(f.get("said_of")) if isinstance(f.get("said_of"), dict) else {}
        still, waiting = {}, {}
        for i in batch.items:
            it = its.one(self.p.events, self.spec, i["id"])
            if it is not None and (not r.states or it.state in r.states):
                still[i["id"]] = int(unhandled.get(i["id"]) or 0) + 1
                if i["id"] in statuses:
                    waiting[i["id"]] = statuses[i["id"]]
        said.update(statuses)
        context = int(res.get("_context") or 0)
        turns = int(f.get("turns") or 0) + 1
        total = round(float(f.get("cost_usd") or 0.0) + (cost or 0.0), 6)
        u = res.get("usage") or {}
        self.ev(SESSION_TURNED, h.id, {
            "run": run, "seq": batch.seq, "unhandled": still, "waiting": waiting, "said_of": said, "marks": {},
            "context": context, "failures": 0, "turns": turns, "cost_usd": total,
            "last_cost": f.get("last_cost") if stopped else round(cost or 0.0, 6),
            "session_id": lane.sid, "opened": True, "waited": waited, "last_turn": ended,
            "tokens_in": int(u.get("input_tokens") or 0) + int(u.get("cache_read_input_tokens") or 0)
            + int(u.get("cache_creation_input_tokens") or 0), "tokens_out": int(u.get("output_tokens") or 0)}, run)
        line = spend_line(b, h.key)
        self.add(TURNED, {"run": run, "session": h.id, "key": h.slot, "turns": 1, "cost_usd": round(cost or 0.0, 6),
                          "context": context, "statuses": statuses, "waited": waited, "started": start, "ended": ended,
                          "items": [i["id"] for i in batch.items], "error": bool(res.get("is_error")) and not stopped,
                          "line": line, **metered_note(cost, metered),
                          **({"stopped": "cap", "cap": stopped["cap"]} if stopped else {}),
                          **({"asked_again": again} if again else {}),
                          "seconds": round((res.get("duration_ms") or 0) / 1000, 1)}, causedby=run)
        self.measure(b, line, h.id, lane.claude, cost, len(batch.items), "cap" if stopped else None, ended)
        self.recent.append(ended)
        self.recent_slot.setdefault(h.slot, []).append(ended)
        if context >= r.handoff and not res.get("is_error"):
            self.handoff_lane(b, run, h, lane, context)
        self.live("ready", turn=batch.turn, context=context, session=h.id, sessions=self.processes(),
                  last={"run": run, "session": h.id, "cost_usd": cost, "statuses": len(statuses), "at": ended})
        return (1 if res.get("is_error") and not stopped else 0), (cost or 0.0)

    def forward_lane(self, run: str, lane: Lane, res: dict, result: str) -> float | None:
        from .wrapper import say
        total = res.get("total_cost_usd")
        delta = None
        if isinstance(total, (int, float)):
            delta = max(0.0, float(total) - lane.base)
            lane.base = float(total)
        line = {k: v for k, v in res.items() if not k.startswith("_")}
        line.update({"result": result, "total_cost_usd": delta, "num_turns": 1, "session_id": lane.sid,
                     **({"stopped": "cap"} if res.get("_stopped") else {})})
        if lane.usage is not None:
            lane.usage.add_result(line)
        say(**line, run=run)
        return delta

    def forward_dead(self, run: str, sid: str | None, metered: float | None, usage, stopped: bool = False) -> None:
        """A turn that ended with no result (killed at its cap, its process dead, cancelled): its metered cost said as
        the run's, so the run's cost and the day's budget count it (none is reported)."""
        from .wrapper import say
        if metered is None:
            return
        line = {"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "",
                "total_cost_usd": metered, "num_turns": 1, "session_id": sid, **({"stopped": "cap"} if stopped else {})}
        if usage is not None:
            usage.add_result(line)
        say(**line, run=run)

    def measure(self, b, line: str, session: str | None, claude, cost: float | None, items: int,
                stopped: str | None, at: float) -> None:
        """The turn's cost and tokens as measurements of its line (costs/spend.py); a store away is said, never
        raised."""
        from ..costs import spend
        from .wrapper import log
        if not spend.on(self.spec):
            return
        m = getattr(claude, "meter", None)
        used = [k for k, t in (m.tokens() if m is not None else {}).items() if k and any(t.values())]
        try:
            spend.record(self.p, self.name, line, used[0] if used else self.model_of(b), cost,
                         m.total() if m is not None else None, items, session, stopped, at)
        except Exception as e:
            log(f"its turn's cost was not measured: {type(e).__name__}: {e}")

    def handoff_lane(self, b, run: str, h: asg.Holder, lane: Lane, context: int) -> None:
        """Past ``handoff:``: the session writes its state; a fresh session of the same key takes over what it
        holds, from that note."""
        from .wrapper import HANDOFF_PROMPT, MOST_NOTE, log
        from .. import sessionlog
        res = lane.claude.turn(HANDOFF_PROMPT.format(tokens=context), self.cancel, b.timeout or 3600.0) \
            if lane.claude else None
        if res is None:
            log(f"{lane.item}: its handoff got no answer: the session goes on")
            return
        note = "\n".join(x for x in str(res.get("result") or "").splitlines()
                         if not x.strip().startswith("{")).strip()[:MOST_NOTE]
        self.forward_lane(run, lane, res, "")
        f = self.fields_of(h.id)
        self.ev(SESSION_HANDOFF, h.id, {"note": note, "context": context, "run": run}, run)
        self.add("ergostat.resident.handoff", {"handoffs": 1, "from_session": h.id, "note": note[:2000], "run": run,
                                               "context": context}, causedby=run)
        self.ev(HOLD_RELEASED, h.id, {"last_move": "let go of everything it held: handed off to its successor",
                                      "holds": [], "held": list(f.get("held") or []), "marks": {},
                                      "since": self.now()}, run)
        self.close_session(h.id, "session.ran", "handed off", run)
        sid = str(uuid.uuid4())
        item = f"session/{self.name}-{h.slot}-{sid[:8]}"
        _, cenv, cwd = self.env_for(None)
        kept = sessionlog.Kept(self.p, item, self.name, model=self.model_of(b), run=run, block=self.name, cwd=cwd,
                               env=cenv, sid=sid)
        kept.started(resident=self.name, how="handoff", from_session=h.id, key=h.key, slot=h.slot, by=b.resident.by,
                     holds=list(f.get("holds") or []), held=list(f.get("held") or []), since=self.now(),
                     failures=0, opened=False, turns=0, cost_usd=0.0, seq=f.get("seq"), unhandled=f.get("unhandled"),
                     waiting=f.get("waiting"), said_of=f.get("said_of"), marks={}, note=note)
        self.lanes[item] = Lane(item, sid, h.slot, h.key, kept=kept)


WHY_LET_GO = {"left": "it left the block's states (finished)", "rekeyed": "its key changed",
              "failed": "its session failed three turns in a row", "held twice": "another session held it first",
              "ended": "its session ended"}
TOOK = {"new": "new to it", "back": "back to it", "ended": "from an ended session", "failed": "from a failed session"}


def took_words(m: dict) -> str:
    """A hold's move in words, as the session's page shows it (``last_move``): took ticket/3 (back to it)."""
    return f"took {m['item']} ({TOOK.get(m.get('mark') or '', m.get('mark') or 'new to it')}" + \
        (f", {m['from']}" if m.get("from") else "") + ")"


def let_go_words(item: str, why: str) -> str:
    return f"let go of {item}: {WHY_LET_GO.get(why, why)}"


def spend_line(b, key) -> str:
    from ..costs import spend
    return spend.line_of(b, key)


def stop_note(stopped: dict) -> str:
    """What a session is told first at its next turn after one stopped at its cap."""
    calls = stopped.get("pending") or []
    return (f"(Your last turn was stopped at its cost cap, ${stopped['cap']:.2f}"
            + (f", while it waited on {', '.join(calls)} with no result: check what that call did before you do it "
               "again" if calls else "") + ". Finish what you were doing in fewer steps, or say what blocks you.)\n\n")


def metered_note(cost: float | None, metered: float | None) -> dict:
    """The meter beside what was reported, when they are more than a tenth apart (a meter that drifts is seen)."""
    if cost is None or metered is None or max(cost, metered) <= 0:
        return {}
    return {"metered": round(metered, 6)} if abs(cost - metered) > 0.1 * max(cost, metered) else {}


class _PutOff(Exception):
    """A turn that does not fit the run's reserve."""
