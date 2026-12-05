"""The engine's dispatcher and watchdog for blocks that take items (SPEC §9.5).

- **Dispatch.** For each block that takes items: while nothing commands it, or what commands it is on, every item of
  its projection in one of its ``at`` states, not held, not put off (``not_before``), and matching its ``where``, is leased
  to a run of its own, oldest first, while the block's runs in flight (its leases held, from the fold, and the runs
  going here) are fewer than its pool now (``poolnow.py``: its ``pool:``, or its stock's level as the engine last read
  it, at most its ``most``, read in the same hold of the lock as the count and the take). An item put off
  (``not_before``) is looked at again when it falls due. It looks whenever the record has something new (an item reaching its
  state starts a run at once; the lease is caused by that event), woken by the write itself (``notify.py``; another
  process's write by the kernel's file notification, else at its next check, every quarter second), and every second
  besides.
- **The run.** Given its item (its folded fields) and its lease in its input; ``ERGOSTAT_ITEM`` and ``ERGOSTAT_LEASE``
  (the fencing number; the holder is ``ERGOSTAT_RUN``) in its environment; its event lines are about its item by
  default. When it ends, its lease ends: ack when the work moved the item on (to a state of ``to``, or any but where
  it was taken from), nack otherwise (or when it said ``{"nack": ...}``), the why its exit or its own words.
- **The watchdog.** A held lease past its expiry is looked at once more: a line of the item's transcript, an event the
  holder caused about anything, or about an item the holder started (its session), since it was last renewed, renews
  it (``ergostat.lease.renewed``, at that time); otherwise it expires (``ergostat.lease.expired``), and its run, when
  this engine started it, is killed (``kill.py``); what a run says about the item after its lease ended is refused.
  It expires only on a second look at the same expiry, ``grace(ttl)`` after the pass that first found it overdue
  (renewed since, late, and overdue again: a first look again): a renewal the run
  asked for in time may still be on its way into the record (the engine busy, its socket's caller waiting for a
  thread), and a pass that comes late (a loaded machine, one that slept) must not judge on what it has not yet read.
  Just before it writes the expiry, it reads the lease again from the record, and writes nothing when it was renewed
  past the expiry it judged. The expiry names the ``expires`` it judged, so a renewal recorded in the moment between
  that read and the write still wins (the fold refuses it); what reads expiries raw leaves those out
  (``fold.refused_expiries``). A pass looks for at most ``SLICE`` seconds and the dispatch takes work between passes,
  so many overdue leases never hold up a take for another block: the rest are looked at in the passes after, each
  lease once a round, its first look kept.
- **Runs their keepers hold** (``runs: outlive_engine``, SPEC §9.1): as ergostat stops, their leases are not given
  back (``keeping``); a run taken up by the next engine (``adopt``, ``spec/adopt.py``) has its lease renewed as it is
  taken up and, while its keeper says it lives, by the watchdog instead of expired."""

from __future__ import annotations

import threading
import time
import uuid

from ..costs import budget
from ..library import bounds
from ..spec import items as its
from ..spec.ir import DEAD, LEASED, own_kind
from . import ENDED, EXPIRED, RENEWED, TAKEN, areas, faults, frozen, groups, lanes, poolnow
from . import gone as run_gone
from .fold import held
from .kill import kill
from .ready import Ready, ordered, unblocked
from .terms import grace, terms

SOURCE = "ergostat"
LOOK = 0.25           # seconds between looks at the record for something new, when no write wakes it (notify.py)
EVERY = 1.0           # a look at every block's queue, and the watchdog's pass, at least this often
GAP = 0.005           # seconds a look waits after a write wakes it, for the writes that come with it
HOLD = 360.0          # seconds a given-up end stays in ``failing`` once its lease is let go (one 5 min watch.py pass)
SLICE = 0.2           # seconds a watchdog pass looks at leases before the dispatch takes work again (the rest: next pass)


def moved_on(b, it) -> bool:
    """Whether the work moved the item on: to a state of the block's ``to`` (when it has one), or to any state but
    where it was taken from and ``leased``."""
    if it.state in (LEASED, DEAD, *b.takes.at):
        return False
    return not b.takes.to or it.state in b.takes.to


def cycled(b, it, out: dict) -> bool:
    """Whether a run of a block that cycles (``takes: {cycle: true}``) ended well with its item where it took it (still
    held, or put back in a state of ``at``): done, the item back in its state at the back of the queue."""
    return bool(getattr(b.takes, "cycle", False)) and it.state in (LEASED, *b.takes.at) and not out.get("exit")


def terminal(spec, kind: str | None, state: str | None) -> bool:
    """Whether an item in this state is finished: a dead letter, or in its projection's last state (``dead`` aside)."""
    if state == DEAD:
        return True
    k = spec.items.get(kind or "")
    rest = [x for x in (k.states if k else []) if x != DEAD]
    return bool(rest) and state == rest[-1]


class Dispatcher:
    def __init__(self, eng):
        self.e, self.p = eng, eng.p
        self.going: dict[str, dict[str, dict]] = {}   # block → item → {run, fence, block}: the runs going here
        self.ours: set[str] = set()                   # the runs this engine took whose leases have not ended
        self.holding = False                          # whether the last watch found a lease held (one outlives its block)
        self.me = run_gone.me(self)                   # the engine its leases name (gone.py)
        self.watched = False                         # whether a watch has read every lease (the engine's start behind it)
        self.lock = threading.RLock()
        self.ends = threading.Lock()                  # finish's read and its write of lease.ended, as one
        self.seq = 0
        self.kept = Ready()                           # the items a look needs, followed as events arrive (ready.py)
        self.stale = True                             # read the record again before the next use: once a look, and after a take
        self.due = float("inf")                       # when the first item put off (not_before) may be taken
        self.due_now: set[str] = set()                # items put off that may be taken now (their daemon revived)
        self.overdue: dict[tuple, float] = {}         # (item, fence, expires) → when (monotonic) a pass first found it overdue
        self.passed: set[str] = set()                 # the held items a round of the watchdog has looked at so far
        self.behind = False                           # the last pass ran out of its slice: the next comes at the next look
        self.mine: dict[str, tuple] = {}              # run → (block, item, fence): the leases taken here, not yet ended
        self.unread: set[str] = set()                 # blocks whose pool's stock has no reading, said once
        self.hold: str | None = None                  # why the last trip check could not read its inputs: pool 0 till one can
        self.looks_failing: tuple[str, float] | None = None  # (the latest error, since when: wall) while every look meets one
        self.ending: dict[str, tuple] = {}            # run → (block, item, fence, out, since): its end tried, not done
        self.dropped: dict[str, tuple] = {}           # run → (item, since, let go at|None): the ends given up (``failing``)
        self.holds = faults.Holds(eng)                # each queue held while its shared environment is not healthy
        self.groups = groups.Groups(eng)              # each value of a hold-by field held while it fails together
        self.marks: dict[str, int] = {}               # run → its block's count of unhealthy looks when it was taken
        self.keeping: set[str] = set()                # runs their keepers hold (SPEC §9.1): never given back as we stop
        self.adopted: set[str] = set()                # of those, the ones taken up from an engine before this one

    @property
    def spec(self):
        """The model as it is now: a lease taken under an earlier one is still held, renewed and fenced as it was."""
        return self.e.spec

    @property
    def blocks(self) -> list:
        spec = self.spec
        return [b for b in spec.blocks.values() if b.takes and b.machine and self.e.own(f"block.{b.name}", spec)]

    def kinds(self) -> list[str]:
        """The projections whose leases are watched: every projection of the model's own (a lease outlives the block that took it),
        of the engine's shard (SPEC §9.8: a projection is in the shard of the blocks that take it, else of its system)."""
        spec = self.spec
        return [k for k in spec.items if own_kind(k) and self.e.own(f"projection.{k}", spec)]

    # ---- the clock

    def run(self) -> None:
        from ..notify import of
        board = of(self.p.events)
        mark = board.n if board else 0
        last = 0.0
        while not self.e.stop.is_set():
            try:
                seq = self.p.events.last_seq()
                mono = time.monotonic()
                if seq != self.seq or mono - last >= EVERY or time.time() >= self.due or self.behind:
                    self.seq = seq
                    self.due = float("inf")
                    if mono - last >= EVERY or self.behind:
                        if mono - last >= EVERY:
                            last = mono
                            if self.spec.operating and self.e.leads():   # the trips, once a second, by the lead alone (§9.5)
                                self.trip()
                            try:                             # (on its own: a failed recovery skips no watch, no tick)
                                budget.recover(self.p, self.spec)    # (at most once a minute: SPEC §9.9)
                            except Exception as e:
                                self.e.say(f"budget: recovery: {type(e).__name__}: {e}")
                            if self.spec.budget is not None and self.e.leads():   # the cost of AI work by line, daily
                                from ..costs import spend
                                spend.later(self.p, self.spec)       # (on a thread of its own, when due)
                        self.behind = False
                        if self.blocks or self.holding:      # (a model with no block that takes: nothing to watch)
                            self.watch()
                    self.note(self.tick())
            except Exception as e:                             # the next look tries again
                self.e.say(f"leases: {type(e).__name__}: {e}")
                self.note(f"{type(e).__name__}: {e}")
            wait = max(0.0, min(LOOK, self.due - time.time()))      # (an item put off is due before the next look)
            if board is None:
                self.e.stop.wait(wait)
                continue
            was, mark = mark, board.wait(mark, wait)
            if mark != was:
                self.e.stop.wait(GAP)

    # ---- operating states (SPEC §9.5)

    def trip(self, now: float | None = None) -> None:
        """The trips looked at, under the lock across their read, decision and write. Inputs that cannot be read hold
        dispatch at pool 0 until a look reads them cleanly."""
        from ..operating import trips
        with self.lock:
            try:
                self.hold = trips.check(self.p, self.spec, now, say=self.e.say)
            except Exception as e:                             # a write that raised holds too (worst case, lesson-3)
                self.hold = f"the trips could not be checked: {type(e).__name__}: {e}"
        if self.hold:
            self.e.say(f"operating: {self.hold}")

    def cap(self) -> tuple[int | None, str]:
        """The pool the operating state in force allows each block that takes items (None: no cap), and why. A model
        that declares no state reads nothing."""
        if not self.spec.operating:
            return None, ""
        if self.hold:
            return 0, self.hold
        from ..operating.fold import in_force
        _, pool, why = in_force(self.p, self.spec)
        return pool, why

    def flying(self, b, but: str) -> int:
        """The block's runs in flight, from the fold and here, besides the item ``but``."""
        self.stale = True
        every, _ = self.items_of(b.takes.kind)
        mine = {i.id for i in every if (held(i.fields) or {}).get("block") == b.name}
        return len((mine | set(self.going.get(b.name, {}))) - {but})

    def entered_meanwhile(self, b, it, lease: dict, run: str, fence: int, inline: bool) -> bool:
        """Read again just after the lease was written (everything recorded before it is seen): when the cap leaves
        no room for this run now, counting those in flight, the lease ends at once, uncounted, and no run starts. A
        run by hand (``inline``) ignores the block's pool, so only pool 0 gives it back."""
        pool, why = self.cap()
        if pool is None or (pool > 0 and (inline or self.flying(b, it.id) < pool)):
            return False
        self.p.events.add(ENDED, item=it.id, source=SOURCE, causedby=run,
                          data={"projection": it.kind, "run": run, "fence": fence, "how": "nack", "why": why, "count": False,
                                **self.after(it, lease, False)})
        self.e.say(f"{b.name}: gave {it.id} back at once: {why}")
        return True

    # ---- dispatch

    def items_of(self, kind: str) -> tuple[list, object]:
        """A projection's items a look needs, the latest first: those in a state a block takes from, and those held (every
        item of the projection, read whole, when the record has no item index); and the index they were read from."""
        ix = self.kept.ix if not self.stale else self.kept.follow(self.p.events, self.spec, self.kinds, lambda: self.blocks)
        if ix is None:
            return its.project(self.p.events, self.spec, kind, transcript=False), None
        self.stale = False
        return self.kept.of(kind), ix

    @staticmethod
    def whole(ix, it):
        """An item as ``items.project`` reads it, its moves with it (a look reads them only of the items it takes)."""
        if ix is None:
            return it
        with ix.lock:
            got = ix.items(it.kind, ids=[it.id])
        return got[0] if got else it

    def handing(self, daemon: str) -> int:
        """Runs taken for this daemon's blocks and not yet held by it (their threads starting)."""
        return sum(1 for x in self.blocks if x.params.get("daemon") == daemon
                   for g in self.going.get(x.name, {}).values() if not self.e.daemons._held(g["run"]))

    def going_items(self) -> set[str]:
        return {i for g in self.going.values() for i in g}

    def going_runs(self) -> list[dict]:
        with self.lock:
            return [g for runs in self.going.values() for g in runs.values()]

    @property
    def failing(self) -> tuple[str, float] | None:
        """The looks' standing error; else an end given up (since first tried), while held and ``HOLD`` after."""
        if self.looks_failing:
            return self.looks_failing
        for run, (item, since, gone) in list(getattr(self, "dropped", {}).items()):
            if gone is None or time.time() - gone < HOLD:
                return f"the end of run {run}'s lease on {item} was given up (another end held the lock)", since
            self.dropped.pop(run, None)
        return None

    @failing.setter
    def failing(self, v) -> None:
        self.looks_failing = v

    def note(self, error: str | None) -> None:
        """A look's error (None: a look with none): while every look meets one, ``failing`` is the latest and since when
        the looks began failing, whatever each says (the engine's heartbeat carries it; health and the pipeline watch
        report one standing past two minutes)."""
        was = self.looks_failing
        self.looks_failing = None if error is None else (error[:300], was[1] if was else time.time())

    def tick(self) -> str | None:
        """Lease what each block may take now, and start a run for each. The record is read once a look, and again after
        each lease it takes (each block sees what the blocks before it took): not once for every block, which kept the
        look waiting on the item index behind every reading's count (docs/proposals/scale.md). One block's error stops
        no other's look: it is said, and the first is returned."""
        now = time.time()
        self.stale = True
        cap = self.cap()[0] if self.blocks else None       # (read once a look: a state never raises a block's pool)
        first = None
        for b in self.blocks:
            if self.e.stop.is_set() or b.name in self.e.held:
                return first
            try:
                self.tick_block(b, now, cap)
            except Exception as e:                             # (one block's trouble: the others are still dispatched)
                self.e.say(f"leases: {b.name}: {type(e).__name__}: {e}")
                first = first or f"{b.name}: {type(e).__name__}: {e}"
                self.stale = True
        return first

    def tick_block(self, b, now: float, cap: int | None = None) -> None:
        if not self.holds.open(b):                             # its shared environment is down, or unknown: it waits
            return
        cmd, _ = self.e.command_of(b)
        if cmd is not None and not cmd:                        # commanded, and nothing commands it now: it takes nothing
            return
        if b.params.get("fresh") and (self.going.get(b.name) or not self.e.fresh_gate(b)):
            return                                             # fresh: true: one at a time, each on a newer reading
        with self.lock:
            every, ix = self.items_of(b.takes.kind)
            mine = {i.id for i in every if (held(i.fields) or {}).get("block") == b.name}
            pool = self.pool_now(b)                            # (a state only lowers it: min, never more)
            room = min(pool, pool if cap is None else cap) - len(mine | set(self.going.get(b.name, {})))
            if b.params.get("daemon"):               # the daemon's room, shared by every block it serves (SPEC §9.7)
                room = min(room, self.e.daemons.free(b.params["daemon"]) - self.handing(b.params["daemon"]))
            if room <= 0:
                return
            got, hurry = self.in_order(b, self.ready(b, every, now))
            got, on = areas.only(self, b, self.groups.only(b, got, every, now), every), {}
            if b.takes.lanes:                        # (apart by a field, on top, within its resources: SPEC §9.5)
                got, on = lanes.choose(self, b, every, got, room, now)
            taken, missed = [], set()
            try:
                for it in got[:room]:
                    if taken and getattr(b, "pool_exact", False):   # (exact: the stock counted again before each lease)
                        pool = self.pool_now(b)
                        if min(pool, pool if cap is None else cap) - len(mine | set(self.going.get(b.name, {})) | set(taken)) <= 0:
                            break
                    if missed.intersection(on.get(it.id, ())):   # (on a lane planned this look and not taken: no lane)
                        missed.add(it.id)
                        continue
                    self.stale = True
                    if self.take(b, self.whole(ix, it), **({"on": on[it.id]} if on.get(it.id) else {})):
                        taken.append(it.id)
                        if it.id in hurry:
                            frozen.broken(self, b, it.id, hurry[it.id], SOURCE)
                    else:
                        missed.add(it.id)
            finally:
                if b.takes.frozen:                       # (the window less what was taken, even past an error)
                    frozen.settle(self, b, taken, SOURCE)

    def in_order(self, b, got: list) -> tuple[list, dict]:
        """The items a block may take, in the order it takes them (``ready.ordered``, then its frozen window: SPEC §9.5),
        and the urgent among them that would go ahead of a frozen window (→ the record of it)."""
        got = ordered(b, unblocked(self, b, got))
        return frozen.order(self, b, got, SOURCE) if b.takes.frozen else (got, {})

    def pool_now(self, b) -> int:
        """The block's pool now: its ``pool:``, or its stock's level as the engine last read it (a stored value: no
        sensor runs here: sample-and-hold, so it lags its own takes until the stock is read again), at most its ``most``;
        with ``exact: true``, the stock's item sensor counted now from the record. Unread: 0, said once until it is
        read again (not said before the engine's first pass has loaded the readings: still 0 then)."""
        if b.pool_now is None:
            return b.pool
        v = self.e.get(b.pool_now)
        if getattr(b, "pool_exact", False):                # (exact: its items counted now, not its last reading)
            got = poolnow.read_exact(self.p, self.spec, b)
            v = v if got is None else got
        if poolnow.unread(v) and self.e.measured:
            if b.name not in self.unread:
                self.unread.add(b.name)
                self.e.say(f"{b.name}: its pool ({b.pool_now}) has no reading: it takes nothing new")
        else:
            self.unread.discard(b.name)
        return poolnow.now(b, v)

    def ready(self, b, every, now: float) -> list:
        """The items a block may take now, in the order it takes them: oldest in its first state first. A ``where:``
        value ``${REF}`` is the model's number now (spec/modelvalues.py: ``round: ${aux.round}``), looked at again at
        each look, so a value a block or a person changes changes what is ready."""
        from ..spec.modelvalues import where_now
        busy = self.going_items()
        where = b.takes.where
        if where and any("${" in str(v) for v in where.values()):
            where = where_now(where, self.e.model_values())
        got = []
        k = self.spec.items.get(b.takes.kind)
        if getattr(k, "computed_late", None) and self.kept.ix is not None:   # (fields that read another item: read
            from ..spec.itemrefs import fill                               # again at each look, so a change to that
            fill(self.kept.ix, [i for i in every if i.state in b.takes.at and not held(i.fields)
                                and i.id not in busy], {k.name: k})        # item is seen at the next look: F4)
        for i in every:
            if i.state not in b.takes.at or held(i.fields) or i.id in busy or not its.matches(i, where):
                continue
            after = float((i.fields.get("lease") or {}).get("not_before") or 0)
            if after > now and i.id not in self.due_now:   # put off: looked at again when it falls due
                self.due = min(self.due, after)
                continue
            got.append(i)
        return sorted(got, key=lambda i: (b.takes.at.index(i.state), i.entered, i.first))

    def once(self, b, why: str, outcome: dict | None = None) -> list[str]:
        """A run asked for by hand (``ergostat block NAME --now``): it leases the next item the block would take, and
        runs here, at once, whatever its pool; with nothing to take, nothing runs; under an operating state's pool 0,
        nothing runs either. A take the budget refused is said in ``outcome["refused"]``."""
        cap, capwhy = self.cap()
        if cap == 0:
            self.e.say(f"{b.name}: not run: {capwhy} (pool 0)")
            return []
        out: dict = {}
        with self.lock:
            every = its.project(self.p.events, self.spec, b.takes.kind, transcript=False)
            got, hurry = self.in_order(b, self.ready(b, every, time.time()))
            got = areas.only(self, b, got, every)
            started = None
            try:
                started = self.take(b, got[0], inline=True, out=out) if got else None
                if started and got[0].id in hurry:
                    frozen.broken(self, b, got[0].id, hurry[got[0].id], SOURCE)
            finally:
                if b.takes.frozen:
                    frozen.settle(self, b, [got[0].id] if got and started else [], SOURCE)
        if out.get("refused"):
            if outcome is not None:
                outcome["refused"] = out["refused"]
            self.e.say(f"{b.name}: refused: budget: {out['refused']}")
            return []
        if started is None:
            self.e.say(f"{b.name}: nothing to take ({b.takes.kind} at {', '.join(b.takes.at)})")
            return []
        return self._work(*started, why=why)

    def take(self, b, it, inline: bool = False, out: dict | None = None, on: tuple = ()):
        self.due_now.discard(it.id)
        mark = self.holds.mark(b.name)                            # (before the take: an outage from here on counts)
        t = terms(self.spec, b)
        lease = it.fields.get("lease") if isinstance(it.fields.get("lease"), dict) else {}
        fence = int(lease.get("fence") or 0) + 1
        run = uuid.uuid4().hex
        cause = it.moves[-1]["event"] if it.moves else None      # what brought it to the state it is taken from
        key = f"{b.name} {it.id}"
        with self.e.lock:                  # (the stop is set under this lock: a take that passes waits it out in close)
            if self.e.stop.is_set():
                return None                                       # ergostat is stopping: nothing more is taken
            if not bounds.room(self.e, b):                        # an untrusted library's runs at once: counted and
                return None                                       # reserved here, before its lease is written (SPEC §2a)
            bounds.hold(self.e, key, b)
            self.ours.add(run)                                    # (before its write: a lease of ours is never missed)
        data = {"item": it.id, "projection": it.kind, "run": run, "block": b.name, "fence": fence, "ttl": t["ttl"], "max": t["attempts"],
                "back": it.state, "tier": t["tier"], "attempt": int(lease.get("attempts") or 0) + 1, "engine": self.me,
                **({"on": list(on)} if on else {})}             # (a lane on top of these: leases/lanes.py)
        spec = self.spec
        try:
            def write(more: dict | None = None) -> dict:
                return self.p.events.add(TAKEN, item=it.id, source=SOURCE, causedby=cause, data={**data, **(more or {})})
            ev, no = (write(), None) if spec.budget is None else budget.permit(self.p, spec, b, write, run)
            if ev is None:                                        # the budget refused it: no lease, nothing marked
                self.ours.discard(run)
                with self.e.lock:
                    self.e.running.discard(key)
                if out is not None:
                    out["refused"] = no
                return None
            now = its.one(self.p.events, spec, it.id, it.kind)
            got = held(now.fields) if now else None
            back = (not got or got.get("holder") != run           # someone else took it first: the fold refused this one,
                    or self.spec.operating and self.entered_meanwhile(b, now, got, run, fence, inline))  # or given back
        except BaseException:
            budget.OPEN.discard(run)
            with self.e.lock:
                self.e.running.discard(key)
            raise
        if back:                                                  # lost to another holder, or given back: nothing ran
            if run in budget.OPEN:                                # (nothing ran: its reserve given back)
                budget.close(self.p, b.name, run, 0.0, "not run: another holder won, or a state gave it back")
            self.ours.discard(run)
            with self.e.lock:
                self.e.running.discard(key)
            return None
        self.mine[run] = (b, it.id, fence)                        # (close() gives it back, whatever its run's end does)
        self.marks[run] = mark
        self.groups.taken(b, it.fields, run)                      # (of a held group: its probe)
        self.resources(ev)
        self.going.setdefault(b.name, {})[it.id] = {"run": run, "fence": fence, "block": b, **({"on": tuple(on)} if on else {})}
        if self.e.stop.is_set():                                  # it raced the stop: given back, not counted, not run
            self.give_back(b.name, it.id)
            if run in budget.OPEN:                                # (nothing ran: its reserve given back)
                budget.close(self.p, b.name, run, 0.0, "taken as ergostat stopped: not run")
            with self.e.lock:
                self.e.running.discard(key)
            return None
        self.e.say(f"{b.name}: took {it.id} (lease {fence}, {t['ttl'] / 60:g} min)")
        item = {"id": it.id, "projection": it.kind, "state": it.state, "fields": {k: v for k, v in it.fields.items() if k != "lease"}}
        given = {"fence": fence, "ttl": t["ttl"], "expires": got.get("expires"), "attempt": int(lease.get("attempts") or 0) + 1,
                 "attempts": t["attempts"], "tier": t["tier"], "back": it.state, **({"on": list(on)} if on else {})}
        with self.e.lock:
            given["model"] = (self.e.spec, self.e.version)       # it runs to its end under the model it was taken under
        if inline:
            return b, item, given, run, ev["id"]
        threading.Thread(target=self._work, args=(b, item, given, run, ev["id"]), daemon=True).start()
        return True                                               # (taken: its run started)

    def _work(self, b, item: dict, lease: dict, run: str, taken: str, why: str = "item") -> list[str]:
        slot = self.e.slots.get(b.agent or "")
        out: dict = {}
        moved: list[str] = []
        try:
            if slot:
                slot.acquire()
            try:
                spec, version = lease.pop("model", (None, None))
                if self.e.stop.is_set():                       # taken just as ergostat stopped: not started
                    out["stopped"] = True
                    if run in budget.OPEN:             # (nothing ran: its reserve given back)
                        budget.close(self.p, b.name, run, 0.0, "taken as ergostat stopped: not run")
                    return moved
                moved = self.e.run_block(b, why, extra={"item": item, "lease": lease}, spec=spec, version=version,
                                         item=item["id"], fence=lease["fence"],
                                         run_id=run, cause=taken, outcome=out)
            except Exception as e:
                self.e.say(f"{b.name}: {type(e).__name__}: {e}")
                out.setdefault("note", f"{type(e).__name__}: {e}")
        finally:
            if slot:
                slot.release()
            budget.OPEN.discard(run)         # (not ended by its run: recovery closes it, at its reserve)
            with self.lock:                  # claimed under the lock, ended outside it: once, here or by give_back
                mine = self.going.get(b.name, {}).get(item["id"], {}).get("run") == run
                if mine:
                    self.going[b.name].pop(item["id"], None)
                if out.get("left"):          # we stop, its keeper goes on: its lease stays held, for the next engine
                    self.mine.pop(run, None)
            if mine and not out.get("left"):  # (its lease still held in the fold: a look counts it till it ends)
                try:
                    self.finish(b, item["id"], lease["fence"], run, out)
                except Exception as e:                         # the watchdog ends it later
                    self.e.say(f"{b.name}: ending the lease on {item['id']}: {type(e).__name__}: {e}")
            if not out.get("left"):
                self.keeping.discard(run)
                if out.get("done"):          # a kept run's files, once its lease's end is written (SPEC §9.1)
                    out["done"]()
            with self.e.lock:
                self.e._read_moved(moved, run)              # (its shard's; another's reads them itself)
                self.e.running.discard(f"{b.name} {item['id']}")
                self.e.finished[b.name] = time.time()
                self.e.count_run(b)
        self.e.poke(b.name)
        return moved

    def adopt(self, b, item: str, fence: int, run: str, live: bool) -> None:
        """A kept run an engine before this one started, taken up (``spec/adopt.py``): its lease is ours to end, and
        never given back as we stop. Still going, its lease is renewed now: the time no engine was up is not held
        against it (a lease held by another, a newer fence, is left as it is: the fold refuses its run's lines). A lane
        on top keeps its lease's ``on``, so a base that does not pass stops it (leases/lanes.py ``discard``)."""
        it = its.one(self.p.events, self.spec, item, b.takes.kind) if b.takes and b.takes.lanes else None
        lease = (held(it.fields) if it else None) or {}
        on = lease.get("on") if lease.get("holder") == run and lease.get("fence") == fence else None
        with self.lock:
            self.ours.add(run)
            self.mine[run] = (b, item, fence)
            self.keeping.add(run)
            self.adopted.add(run)
            self.going.setdefault(b.name, {})[item] = {"run": run, "fence": fence, "block": b,
                                                       **({"on": tuple(on)} if on else {})}
        if on:
            lanes.taken_up(self, b, item, run, fence, on)      # (a base that failed before it was in going)
        if live:
            self.renew(item, run, fence, "taken up", b.takes.kind if b.takes else None)

    def renew(self, item: str, run: str, fence: int, seen: str, kind: str | None = None) -> None:
        """The lease on projection ``kind``'s item renewed (a block's ``takes:`` names the projection its leases are on)."""
        it = its.one(self.p.events, self.spec, item, kind)
        lease = held(it.fields) if it else None
        if lease and lease.get("holder") == run and lease.get("fence") == fence:
            self.p.events.add(RENEWED, item=item, source=SOURCE, data={"run": run, "fence": fence, "seen": seen,
                                                                       **({"projection": kind} if kind else {})})

    def taken_up_ended(self, block: str, item: str | None, run: str) -> None:
        with self.lock:
            if item and self.going.get(block, {}).get(item, {}).get("run") == run:
                self.going[block].pop(item, None)
            self.keeping.discard(run)
            self.adopted.discard(run)

    def give_back(self, block: str | None = None, item: str | None = None) -> None:
        """Ergostat stopping: each lease taken here and still going (or the one named) is given back, not counted, so
        that after a restart no item is left leased by a run that never ran, or never ended (the engine's ``close``)."""
        if not self.lock.acquire(timeout=self.e.lock_wait):    # (a look wedged: close never waits for good; the
            self.e.say("leases: not given back (the dispatcher is busy); they expire")   # next watchdog expires them)
            return
        try:                                                   # claimed under the lock (as _work does), ended outside it
            back = [(g["block"], i, g["fence"], g["run"]) for name, runs in self.going.items() for i in list(runs)
                    if (block, item) in ((None, None), (name, i)) and (g := runs.pop(i))]
            if block is None:                                  # and every lease taken here not ended yet (its run's
                back += [(b, i, f, run) for run, (b, i, f) in self.mine.copy().items()]   # own end failed, or under way)
            back = [x for x in back if x[3] not in self.keeping]   # (a run its keeper holds goes on, its lease with it)
        finally:
            self.lock.release()
        for b, i, fence, run in back:
            try:
                self.finish(b, i, fence, run, {"stopped": True})
            except Exception as e:                             # (the next engine's watchdog expires it)
                self.e.say(f"{b.name}: giving back {i}: {type(e).__name__}: {e}")

    def finish(self, b, item: str, fence: int, run: str, out: dict, until: float | None = None) -> None:
        """The run ended: its lease ends, ack or nack. Nothing, when its lease ended already (it expired). The item is
        read once, outside any lock; the fence is checked and the end written under a lock of its own (the item read
        again there when any event about it came since: a lease's end, a line that moved it on), so close()'s
        give-back and the run's own end never both end it, and an end holds that lock for milliseconds. Its turn is
        waited for without the dispatcher's lock, retried with backoff until a ``lock_wait`` before its lease expires
        (or ``until``), ergostat stopping or not; then given up, said with the item and the run, kept in ``dropped``
        (``failing``): the watchdog ends it."""
        self.ending.setdefault(run, (b, item, fence, out, time.time()))
        seq = self.p.events.last_seq()
        kind = b.takes.kind if b.takes else None               # (the projection its lease is on)
        it = its.one(self.p.events, self.spec, item, kind)
        if until is None:
            until = float(((held(it.fields) if it else None) or {}).get("expires") or 0) - self.e.lock_wait
        pause = 0.05
        while not self.ends.acquire(timeout=self.e.lock_wait):
            if time.time() + pause >= until:
                self.dropped[run] = (item, self.ending[run][4], None)
                raise TimeoutError(f"run {run}'s end on {item} given up: another end held the lock till its TTL was near")
            time.sleep(pause)                            # (not the stop's wait: stopping is no reason to drop it)
            pause = min(pause * 2, 5.0)
        try:
            if self.p.events.query(n=1, item=item, after_seq=seq):   # (anything since: ended, renewed, moved on)
                it = its.one(self.p.events, self.spec, item, kind)
            ev = self._finish(b, it, item, fence, run, out)
            self.mine.pop(run, None)
            self.marks.pop(run, None)
            self.ending.pop(run, None)
            self.let_go({run})
        finally:
            self.ends.release()
        if ev is not None:
            self.resources(ev)
            if b.takes and b.takes.lanes and not lanes.passed(b, ev["data"]["how"], ev["data"].get("state")):
                lanes.discard(self, b, item, run, ev["data"].get("why") or f"left {ev['data'].get('state')}")
            if ev["data"]["how"] == "nack":
                dead = (its.one(self.p.events, self.spec, item, kind) or it).state == DEAD
                self.e.say(f"{b.name}: gave {item} back ({ev['data']['why']})" + (": a dead letter now" if dead else ""))

    def _finish(self, b, it, item: str, fence: int, run: str, out: dict) -> dict | None:
        lease = held(it.fields) if it else None
        if not lease or lease.get("fence") != fence or lease.get("holder") != run:
            self.ours.discard(run)                       # (ended already: expired, or given back from outside)
            return None
        data = {"projection": it.kind, "run": run, "fence": fence, "exit": out.get("exit"),
                **({"note": out["note"]} if out.get("note") else {})}
        nack = out.get("nack")
        stopping = self.e.stop.is_set() or out.get("stopped")
        thrown = lanes.out(self, run)
        if thrown and not moved_on(b, it):       # its lane's base did not pass: discarded, no attempt spent
            data.update({"how": "nack", "why": thrown, "count": False})
        elif nack is not None:
            data.update({"how": "nack", "why": nack.get("why") or "given back", **{k: nack[k] for k in ("after", "count", "news")
                                                                                     if nack.get(k) is not None}})
        elif moved_on(b, it):                    # (its lines moved it on as it ran: stopped after, the work stands)
            data["how"] = "ack"
        elif cycled(b, it, out) and not out.get("gone") and not stopping:    # left where it was taken: done (cycle)
            data.update({"how": "ack", "cycle": True})
        elif out.get("gone"):                    # its run's process gone with the engine that held it (gone.py)
            data.update({"how": "nack", "why": out["gone"], "count": False})
        elif stopping:
            data.update({"how": "nack", "why": "stopped with ergostat", "count": False})
        else:
            data.update({"how": "nack", "why": out.get("note") or f"the run ended with {item} still {it.state}"})
        failed = data["how"] == "nack" and data.get("count", True) is not False
        if failed and b.takes.lanes and (under := lanes.unproven(self, b, lease)):    # red on a base not passed
            data.update({"count": False, "why": f"{data['why']} (not counted: it ran on top of {under}, not passed)"})
            failed = None
        if failed and (fault := self.holds.fault(b, self.marks.get(run))):    # its environment down: no attempt spent
            data.update({"count": False, "fault": fault, "why": f"{data['why']} (not counted: {fault})"})
            failed = None                                                       # (nor evidence against its group)
        if failed and (fault := self.groups.fault(b, it.fields)):            # its group held: no attempt spent
            data.update({"count": False, "fault": fault, "why": f"{data['why']} (not counted: {fault})"})
        data.update(self.after(it, lease, data["how"] == "nack" and data.get("count", True) is not False,
                               (lease.get("back") if it.state == LEASED else it.state) if data["how"] == "ack"
                               else None))
        ev = self.p.events.add(ENDED, item=item, source=SOURCE, causedby=run, data=data)
        self.ours.discard(run)
        self.groups.ended(b, it.fields, item, run, True if data["how"] == "ack" else (False if failed else None))
        return ev

    def resources(self, ev: dict) -> None:
        """What holds a resource as long as a lease, told at once (the engine's clock sweeps the same events later, for
        those it did not record itself): the workspace pools (SPEC §12k)."""
        spec = self.spec
        if not spec.workspaces:
            return
        try:
            from ..workspaces import leases as wl
            wl.on_event(self.p, spec, ev)
        except Exception as e:                                   # the sweep tries again
            self.e.say(f"workspaces: {type(e).__name__}: {e}")

    def after(self, it, lease: dict, counted: bool, stays: str | None = None) -> dict:
        """What a lease's end says of its item, for what holds a resource as long as the lease (SPEC §9.5): the item,
        the state it is left in, and whether that is terminal (its projection's last state, or a dead letter), so a
        working copy can be cleaned, or kept while the item waits (under review, back in the queue)."""
        if stays is None:
            n = int(lease.get("attempts") or 0) + (1 if counted else 0)
            stays = DEAD if counted and n >= int(lease.get("max") or 1) else (lease.get("back") or it.state)
        return {"item": it.id, "state": stays, "terminal": terminal(self.spec, it.kind, stays)}

    # ---- the watchdog

    def watch(self, now: float | None = None, mono: float | None = None) -> None:
        """Every held lease past its expiry: renewed by what its holder was seen to do since, or, on a second look
        ``grace(ttl)`` after the first, expired. A pass looks for at most ``SLICE`` seconds, so reading leases' activity
        never keeps the dispatch from taking work for long: the leases not reached are the next pass's (``passed``: a
        round goes on until every held lease has been looked at once), at the next look, after the dispatch's."""
        now = time.time() if now is None else now
        mono = time.monotonic() if mono is None else mono
        stop, was = time.monotonic() + SLICE, len(self.passed)     # (at least one lease a pass: each pass gets on)
        holding = cut = False
        overdue: dict[tuple, float] = {}
        looked, holders = set(), set()
        self.stale = True                                 # (read once a pass: what it records is about the item it looks at)
        try:
            for kind in self.kinds():
                for it in self.items_of(kind)[0]:
                    lease = held(it.fields)
                    holding = holding or lease is not None
                    holders |= {lease["holder"]} if lease else set()
                    if lease and (it.id in self.passed or len(self.passed) > was and time.monotonic() > stop):
                        cut = cut or it.id not in self.passed     # (not reached: its first look, if any, is kept)
                        continue
                    looked.add(it.id)
                    if not lease:
                        continue
                    self.passed.add(it.id)
                    try:                                   # (its run's process gone: released now, whatever its TTL)
                        if run_gone.released(self, it, lease, first=not self.watched):
                            continue
                        if now > float(lease.get("expires") or 0):
                            self.look(it, lease, now, mono, overdue)
                    except Exception as e:                 # (one item's trouble stops no other's look)
                        self.e.say(f"leases: the lease on {it.id}: {type(e).__name__}: {e}")
            self.let_go(set(self.dropped) - holders)     # (every lease read: ended or expired, here or elsewhere)
            if not cut:
                self.watched = True                        # (a round read whole: the engine's start is behind it)
                self.passed = set()
        finally:                                           # (the first looks kept, of the items not reached too)
            self.overdue = {**{k: v for k, v in self.overdue.items() if k[0] not in looked}, **overdue}
        self.holding, self.behind = holding, cut

    def release(self, b, it, lease: dict, why: str) -> bool:
        """End a lease whose run is gone (gone.py), uncounted: under the ends' lock, the item read again there, so an
        end written meanwhile (the run's own, an expiry) wins and nothing is written twice. Whether it was ended."""
        if not self.ends.acquire(timeout=self.e.lock_wait):
            return False                                   # (the next pass tries again)
        try:
            fresh = its.one(self.p.events, self.spec, it.id, it.kind)
            ev = self._finish(b, fresh, it.id, lease["fence"], lease["holder"], {"gone": why}) if fresh else None
        finally:
            self.ends.release()
        if ev is None:
            return False
        self.resources(ev)
        self.e.say(f"{b.name}: gave {it.id} back: {why}")
        return True

    def let_go(self, runs: set[str]) -> None:
        """These runs' given-up ends hold no lease now: each stays in ``failing`` for ``HOLD`` more."""
        for run in runs & {r for r, v in self.dropped.items() if v[2] is None}:
            self.dropped[run] = (*self.dropped[run][:2], time.time())

    def look(self, it, lease: dict, now: float, mono: float, overdue: dict) -> None:
        """A held lease past its expiry: renewed by what its holder was seen to do since; else, a grace after the first
        look at this expiry, expired."""
        ttl = float(lease.get("ttl") or 0)
        if lease["holder"] in self.ending:                 # its run ended: never renewed; its end tried again, else expired
            b, _, fence, out, _ = self.ending[lease["holder"]]
            try:
                return self.finish(b, it.id, fence, lease["holder"], out, until=0.0)
            except Exception as e:
                self.e.say(f"leases: ending the lease on {it.id}: {type(e).__name__}: {e}: it expires")
            self.ending.pop(lease["holder"], None)
            return self.expire(it, lease, now, ttl)
        if lease["holder"] in self.adopted:                # taken up: its keeper says whether it lives (SPEC §9.1)
            proc = self.e.live.get(lease["holder"])
            if proc is not None and proc.poll() is None:
                return self.renew(it.id, lease["holder"], lease["fence"], "keeper", it.kind)
            return                                         # (ended: its end is being written, by its own thread)
        seen = self.activity(it.id, lease)
        if seen is not None and seen > now - ttl:
            self.p.events.add(RENEWED, item=it.id, source=SOURCE, at=seen,
                              data={"projection": it.kind, "run": lease["holder"], "fence": lease["fence"],
                                    "seen": "activity"})
            return
        key = (it.id, lease["fence"], lease.get("expires"))     # (renewed since: a first look again)
        first = overdue[key] = self.overdue.get(key, mono)
        if mono - first >= grace(ttl):                     # (a renewal asked in time may not be recorded yet)
            self.expire(it, lease, now, ttl)

    def expire(self, it, lease: dict, now: float, ttl: float) -> None:
        """The lease expires, unless the fold refuses it (renewed since it was judged): then nothing else is done. Its
        run, when this engine started it, is killed. Held by a run this engine did not take (a previous engine
        process's, its finish never recorded: a hard restart, a crash), its attempt is not counted."""
        fresh = its.one(self.p.events, self.spec, it.id, it.kind)     # (the record now, not the look's index)
        now_held = held(fresh.fields) if fresh else None
        if (not now_held or now_held.get("fence") != lease["fence"]
                or float(now_held.get("expires") or 0) > float(lease.get("expires") or 0)):
            return                                                    # renewed, or ended, since the look: nothing written
        silent = now - float(lease.get("renewed") or lease.get("taken") or now)
        counted = lease["holder"] in self.ours
        fault = counted and self.holds.fault(self.spec.blocks.get(lease.get("block") or ""), self.marks.get(lease["holder"]))
        counted = counted and not fault                               # (silent through an outage: no attempt spent)
        b = self.spec.blocks.get(lease.get("block") or "")
        failed = counted
        if counted and (fault := self.groups.fault(b, fresh.fields)):    # (its group held: no attempt spent)
            counted = False
        ev = self.p.events.add(EXPIRED, item=it.id, source=SOURCE,
                               data={"projection": it.kind, "run": lease["holder"], "fence": lease["fence"],
                                     "block": lease.get("block"),
                                     "silent": round(silent, 1), "ttl": ttl, "expires": lease.get("expires"),
                                     **({} if counted else {"count": False}), **({"fault": fault} if fault else {}),
                                     **self.after(it, lease, counted)})
        after = its.one(self.p.events, self.spec, it.id, it.kind)
        if after is None or any(r["event"] == ev["id"] for r in after.refused):    # (renewed meanwhile: it holds on)
            return
        self.resources(ev)
        self.groups.ended(b, fresh.fields, it.id, lease["holder"], False if failed else None)
        kill(self.e, lease["holder"], f"its lease on {it.id} expired: silent {silent:.0f}s, its TTL {ttl:g}s",
             it.id, lease["fence"], lease.get("block"))
        if b is not None and b.takes and b.takes.lanes:          # (an expired lane did not pass: those on it go)
            lanes.discard(self, b, it.id, lease["holder"], "its lease expired")
        self.e.say(f"{lease.get('block')}: the lease on {it.id} expired (silent {silent / 60:.1f} min)"
                   + (": a dead letter now" if after.state == DEAD else ""))

    def activity(self, item: str, lease: dict) -> float | None:
        """The latest thing the holder was seen to do since its lease was renewed: a line of the item's transcript, an
        event it caused about anything, or an event about an item it started (its session)."""
        since = float(lease.get("renewed") or 0)
        run = lease["holder"]
        latest = None
        got = self.p.events.query(n=1, item=item, type="claude.*", since=since)
        if got:
            latest = got[-1]["time"]
        started = set()
        for e in self.p.events.caused_by(run):
            if e["time"] > since:
                latest = max(latest or 0.0, e["time"])
            if e.get("item") and e["item"] != item and "/" in e["item"] and not e["item"].startswith("ergostat."):
                started.add(e["item"])
        for other in sorted(started)[:20]:
            got = self.p.events.query(n=1, item=other, since=since)
            if got:
                latest = max(latest or 0.0, got[-1]["time"])
        return latest
