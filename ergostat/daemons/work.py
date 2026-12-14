"""What is handed to the daemons (SPEC §9.7): runs, readings, cancels; and push readings and observations taken from
them. A mixin of
the supervisor (``supervise.py``), whose ``slots``, ``draining`` and ``lock`` it reads.

A run is handed over only to the daemon running now under its name, checked and held under the supervisor's lock, so
a restart or a swap between the check and the hold never strands it on a process that is going; and only while its
lease is still its own. A daemon given up takes nothing: a run handed to it is given back at once, uncounted and put
off, and the dispatcher hands its block nothing until it is revived."""

from __future__ import annotations

import json
import time
import uuid

from ..leases.kill import grace
from .observe import why
from .proc import Handle, Process

FAILED_AFTER = 60.0            # seconds a run's item given back by a daemon given up is put off
PUSH_EVERY = 1.0               # a push sensor's readings, at most one a second (more are dropped)


class Hands:
    def _procs(self) -> list[Process]:
        with self.lock:
            return [s.proc for s in self.slots.values() if s.proc] + [p for _, p in self.draining]

    def run_item(self, b, run: str, ctx: dict, env: dict, take, timeout: float | None,
                 item: str | None, fence: int | None) -> tuple[int | None, str, dict | None, dict | None]:
        """One run of ``b`` handed to its daemon, waited for on the run's own thread. Returns its exit (None when it
        never said ``done``), its note, how its item is given back when that is not by its exit (a nack), and its
        resources (a warm process's run only)."""
        name, h = b.params["daemon"], Handle(take, block=b.name)
        limit = time.monotonic() + (timeout or 300.0)
        line = {"op": "item", "run": run, "item": item, "lease": ctx.get("lease"), "input": ctx,
                "env": {k: v for k, v in env.items() if k.startswith("ERGOSTAT_")}}
        checked = not item
        while True:
            with self.lock:
                subs = self.subs(name)
                if not subs or all(s.state == "failed" for s in subs):
                    slot = subs[0] if subs else None
                    why = f"its daemon {name} " + ("has given up: " + slot.why if slot else "is not running")
                    if item and slot is not None:    # (due again at once when it is revived: supervise.py)
                        self.put_off[item] = slot.d.name
                    return None, why, {"why": why, "count": False, "after": FAILED_AFTER}, None
                slot = next((s for s in subs if self._room(s)), subs[0])     # (warm: an idle process of its own)
                ready = self._room(slot)
                if ready and checked:
                    held = slot.proc
                    if item and getattr(held, "kept", False):     # (its lease never given back as we stop: the
                        self.e.dispatch.keeping.add(run)          # daemon goes on with it, kept.py)
                    held.hold(run, h, None if slot.d.warm else line)
                    break
            if ready and not checked:                # its lease still its own (read outside the lock), then held
                if not self._leased(item, run, fence):
                    return None, "its lease ended before it was handed over", None, None
                checked = True
                continue
            if time.monotonic() > limit:
                return None, f"its daemon {name} took no run within its timeout ({slot.state})", {"why": "", "count": False}, None
            slot.up.wait(min(0.2, max(0.0, limit - time.monotonic())))   # (a restart, a swap, room: looked at again)
            time.sleep(0.02)
            checked = not item                       # (after a wait its lease is read again before it is held)
        if slot.d.warm:                              # (its CPU noted outside the lock: /proc on Linux is slow)
            held.hand(run, line)
        if not h.done.wait(max(0.0, limit - time.monotonic())):
            self.cancel(run, "its timeout")
            h.done.wait(grace() + 7)
            return h.code, h.note or f"stopped after its timeout of {timeout:g}s", self._back(h), h.resources
        return h.code, "stopped as the owner asked" if h.asked and h.code else h.note, self._back(h), h.resources

    @staticmethod
    def _room(slot) -> bool:
        p = slot.proc
        return slot.state == "running" and p is not None and len(p.runs) < slot.d.concurrency and not p.recycle

    @staticmethod
    def _back(h: Handle) -> dict | None:
        return {"why": h.note, "count": False} if h.requeue else None

    def _leased(self, item: str, run: str, fence: int | None) -> bool:
        from ..leases.fold import held
        from ..spec import items as its
        it = its.one(self.e.p.events, self.e.spec, item)
        lease = held(it.fields) if it else None
        return bool(lease) and lease.get("holder") == run and (fence is None or lease.get("fence") == fence)

    def free(self, name: str) -> int:
        """How many more runs the daemon may hold, whichever block hands them (the dispatcher's room)."""
        with self.lock:
            return sum(int(self._room(s)) if s.d.warm else s.d.concurrency - (len(s.proc.runs) if s.proc else 0)
                       for s in self.subs(name) if s.state != "failed")    # (warm: only a process running, idle)

    def _held(self, run: str) -> tuple[Process, Handle] | None:
        for p in self._procs():
            with p.lock:
                if run in p.runs:
                    return p, p.runs[run]
        return None

    def cancel(self, run: str, why: str, asked: bool = False, killing: bool = False) -> bool:
        """``cancel`` sent for a run a daemon holds (restarted if it holds it past the grace); False when none does."""
        got = self._held(run)
        if got is None or got[1].done.is_set():
            return False
        p, h = got
        h.asked = h.asked or asked
        if killing:                                  # (its lease expired: the run's note says so, leases/kill.py)
            with self.e.lock:
                self.e.killing[run] = why
        with p.lock:                                 # (with ``hand``'s: never sent before its run's line)
            if h.cancelled is None:
                h.cancelled = time.monotonic()
                if h.sent:                           # (not yet sent: ``hand`` refuses it)
                    p.send({"op": "cancel", "run": run})
                p.log.write(f"cancel {run[:8]}: {why}\n")
        return True

    def holds(self, block: str) -> list[str]:
        """The runs of that block its daemons hold now."""
        runs = []
        for p in self._procs():
            with p.lock:
                runs += [r for r, h in p.runs.items() if h.block == block]
        return runs

    def stop_block(self, block: str) -> bool:
        """The owner's ``block NAME --stop``: each run of that block a daemon holds, cancelled."""
        return any([self.cancel(r, "the owner's stop", asked=True) for r in self.holds(block)])

    def read(self, s, answer) -> bool:
        """A reading asked of a sensor's daemon, never waited on: ``answer(value, why)`` is called once, later. False
        (nothing asked, nothing answered) when its daemon has given up: that is said once, by the daemon."""
        with self.lock:
            slot = self.slots.get(s.daemon)
            if slot is not None and slot.state == "failed":
                return False
            p = slot.proc if slot is not None and slot.state == "running" else None
        if p is None:
            answer(None, f"its daemon {s.daemon} is {slot.state if slot else 'not running'}")
            return True
        from .. import vclock
        release = vclock.hold()                         # (a replay's clock waits for the answer, as for a child)

        def answered(v, why, answer=answer):
            try:
                answer(v, why)
            finally:
                release()
        req = uuid.uuid4().hex[:16]
        p.ask(req, Handle(answer=answered, deadline=time.monotonic() + s.timeout),
              {"op": "read", "sensor": f"{s.of.name}.{s.name}", "request": req})
        return True

    def _pushed(self, daemon: str, sensor, value) -> bool:
        s = self.push.get((daemon, sensor)) if isinstance(sensor, str) else None
        if s is None or isinstance(value, bool) or not isinstance(value, int | float):
            return False
        now = time.monotonic()
        if now - self.pushed_at.get(s.series, 0.0) >= PUSH_EVERY:     # (more than one a second: dropped, not flooding)
            self.pushed_at[s.series] = now
            self.e.results.put((s, float(value), "", time.time(), None))
            self.e.wake.set()
        return True

    def _observed(self, daemon: str, sensor, obj: dict, now: float | None = None) -> bool:
        """An observation line of a sensor this daemon serves, read at ``now``, recorded as that sensor's (as a
        ``run:`` sensor's output is), within the cap (``observe.py``); False for any other sensor (never recorded
        under another), or once ergostat's stop has said the drops."""
        if sensor is None:                              # an event line of the daemon's own (a collector's)
            return self._own_event(daemon, obj, now)
        from .proc import METRIC
        if sensor == METRIC:                            # a metric sample line (SPEC §6, *Metric samples*)
            return self._metric(daemon, obj["line"])
        with self.lock:
            s = self.observers.get((daemon, sensor)) if isinstance(sensor, str) else None
        if s is None:
            return False
        from ..spec.engine import observations
        seen, refused = observations(json.dumps({k: v for k, v in obj.items() if k != "sensor"}))
        if not seen and not refused:                    # (neither taken nor refused, as {"message": "text"}: the log's,
            return False                                # never lost unsaid)
        ok, closed = self.observed.admit(sensor, now)   # (counted only once routed: the windows are the sensors')
        if ok is None:
            return False
        if closed:
            self._dropped(sensor, closed)
        if ok:
            self.e._observer(sensor)(seen, refused)
        return True

    def _metric(self, daemon: str, text: str) -> bool:
        """A daemon's metric sample line, taken by whoever of it has ``metrics:``: the sensor a JSON sample's
        ``sensor`` names (one this daemon serves); else the collector, a program block naming this daemon (the first by
        name); else its one sensor with metrics. False (dropped, said in its log) when none takes it."""
        from ..freemetrics import Refused, parse_line
        who = None
        if text.startswith("{"):
            tag = json.loads(text).get("sensor")
            if tag is not None:
                with self.lock:
                    s = self.observers.get((daemon, tag)) if isinstance(tag, str) else None
                if s is None or not s.metrics:
                    return False
                who = (tag, s.metrics)
        if who is None:
            who = self._metric_owner(daemon)
        if who is None:
            return False
        sink = self.e.metric_sink(*who)
        try:
            got = parse_line(text)
            if got is not None:
                sink.take([got])
        except Refused as err:
            sink.take([], [(text[:200], str(err))])
        return True

    def _metric_owner(self, daemon: str):
        """Who takes a daemon's untagged samples: ``(name, metrics)``, or None. Worked out once per model."""
        spec = self.e.spec
        kept = spec.lookups().kept
        key = f"daemons.metrics.{daemon}"
        if key not in kept:
            blocks = sorted((b.name, b.params["metrics"]) for b in spec.blocks.values()
                            if b.params.get("daemon") == daemon and b.params.get("metrics"))
            sensors = [(f"{s.of.name}.{s.name}", s.metrics) for s in spec.sensors() if s.daemon == daemon and s.metrics]
            kept[key] = blocks[0] if blocks else sensors[0] if len(sensors) == 1 else None
        return kept[key]

    def _own_event(self, daemon: str, obj: dict, now: float | None) -> bool:
        """A daemon's event line tagged with no run or sensor: what a collector that runs forever saw, recorded as a
        block's printed event is, from the daemon (its name the source), every one: a collector's events are the record,
        so none is dropped for coming fast (a sensor's observations are capped; these are not). Its item is optional (an event about no item, as a raw stream's is, until a materialization keys it)."""
        from .. import runner as old
        obj, why = old.keyed(obj)
        t = obj.get("event")
        if why is None and (not isinstance(t, str) or not old.TYPE_NAME.match(t)
                            or t.startswith((*old.OWN_TYPES, "block.", "person.", "sensor."))):
            why = f"{str(t)[:60]!r}: an event type is lowercase words joined by dots, and not ergostat's own"
        item = obj.get("item")
        if why is None and item is not None and not isinstance(item, str):
            why = "item must be a string: what the event is about"
        data = obj.get("data") if obj.get("data") is not None else {}
        if why is None and not isinstance(data, dict):
            why = "data must be an object"
        if why is not None:
            self.e.p.events.add("agent.refused", item=daemon, source="ergostat", data={"why": why, "line": obj})
            self.e.say(f"daemon {daemon}: {why}")
            return True
        self.e.p.events.add(t, item=item, source=daemon, data=data)
        return True

    def _dropped(self, sensor: str, n: int) -> None:
        self.e.p.events.add("sensor.refused", item=sensor, source="ergostat", data={"why": why(n), "dropped": n})
        self.e.say(f"sensor {sensor}: {why(n)}")

    def flush_observed(self, every: bool = False) -> None:
        for sensor, n in self.observed.flush(every=every):
            self._dropped(sensor, n)
