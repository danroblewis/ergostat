"""The virtual clock a replay runs on (``ergostat run --replay FILE``, docs/DEVELOPMENT.md, *Replaying a recording*).

Installed at ergostat's import when ``ERGOSTAT_VCLOCK`` is set (``ergostat/__init__.py``), before any other module of
ergostat binds a clock function, so ``time.time``, ``time.monotonic``, ``time.sleep``, the waits of ``threading`` (a
``Condition``'s, so an ``Event``'s, a ``queue.Queue``'s and a ``Timer``'s) and ``time.strftime`` with no time all read
one clock. ``perf_counter`` stays real: it measures how long work took, and bounds searches by wall time.

Two kinds, by ``ERGOSTAT_VCLOCK_SPEED``:

- **fast** (``--fast``): the clock stands still while anything works and jumps when nothing does. The replaying
  process (the *lead*) counts its threads: one is busy unless it waits on the clock (a sleep, a wait with or without a
  timeout). When none is busy, the clock moves to the earliest deadline and wakes that one waiter alone (ties broken
  by the thread's function and the order it began waiting), then waits for quiet again: so a replay is one thread's
  step at a time, the same each time. A thread waiting on a child process (``subprocess``) is busy, so a child takes
  no time. Child processes (blocks' and sensors' programs, ``python -m ergostat.library.run ...``) are *followers*:
  their ``time.time`` reads the lead's clock from a shared file (``ERGOSTAT_VCLOCK``: one 8-byte double, mapped);
  their ``monotonic``, ``perf_counter`` and sleeps stay real (budgets and pauses of their own).
- **scaled** (``--speed X``): virtual time is the recording's start plus X times the real time since the replay began;
  every sleep and wait lasts 1/X as long. Children compute the same from the environment (the monotonic clock is the
  machine's).

Seeds: ``random`` and ``uuid.uuid4`` are seeded from ``ERGOSTAT_VCLOCK_SEED`` (a child's from the seed, its
arguments and the time it started at), and the replay runs with ``PYTHONHASHSEED`` pinned (``replay.py``).

What a thread blocked outside the clock does (a socket's ``accept``, a kqueue): it would look busy forever. Such a
thread says so (``apart()``: not counted). A stall (busy, nothing moving, ``ERGOSTAT_VCLOCK_STALL`` real seconds) is
said with the busy threads' places, and the clock moves on anyway (the replay is then not exact)."""

from __future__ import annotations

import _thread
import hashlib
import mmap
import os
import random
import struct
import subprocess
import sys
import threading
import time
import uuid

ENV = "ERGOSTAT_VCLOCK"                 # the clock's file; set, ergostat installs the clock at its import
ENV_ROLE = "ERGOSTAT_VCLOCK_ROLE"       # lead (the replaying engine: it moves the clock) or follow (a child)
ENV_START = "ERGOSTAT_VCLOCK_START"     # the virtual epoch it starts at
ENV_SPEED = "ERGOSTAT_VCLOCK_SPEED"     # fast, or the speed (simulated seconds a real second)
ENV_R0 = "ERGOSTAT_VCLOCK_R0"           # (scaled) the machine's monotonic clock when it started
ENV_SEED = "ERGOSTAT_VCLOCK_SEED"
ENV_NOW = "ERGOSTAT_VCLOCK_NOW"         # (fast) the time now, for a child that cannot read the file
ENV_STALL = "ERGOSTAT_VCLOCK_STALL"     # real seconds busy with nothing moving before the clock moves on anyway
ENV_SERIAL = "ERGOSTAT_VCLOCK_SERIAL"   # (fast) 1: one child process at a time, in a fixed order

_REAL = {name: getattr(time, name) for name in ("time", "time_ns", "monotonic", "monotonic_ns", "sleep", "localtime",
                                               "gmtime", "strftime", "ctime", "asctime", "perf_counter")}
_real_wait = threading.Condition.wait
_real_notify = threading.Condition.notify
_real_start = threading.Thread.start
_real_join = threading.Thread.join
_real_shutdown = threading._shutdown
_real_uuid4 = uuid.uuid4
_allocate = _thread.allocate_lock
# a sleep from these is real: they poll something real (a child process, a socket) and must not move the clock
_REAL_SLEEPERS = ("subprocess", "socketserver", "selectors", "http.", "urllib.", "multiprocessing", "asyncio", "ssl")

CLOCK = None                            # the installed clock, or None (real time)


def installed() -> bool:
    return CLOCK is not None


def replaying() -> bool:
    """This process replays a recording (it leads the clock): daemons, journals and transcripts are not followed."""
    return CLOCK is not None and CLOCK.lead


def real_time() -> float:
    return _REAL["time"]()


def real_monotonic() -> float:
    return _REAL["monotonic"]()


def apart() -> None:
    """The calling thread blocks outside the clock (a socket's accept, a kqueue) and is not counted as busy."""
    if CLOCK is not None:
        CLOCK.apart()


class _Child:
    """``with vclock.child():`` the calling thread waits on a child process it polls (sleeping between looks): its
    sleeps and waits are real meanwhile, and it counts as busy, so a child takes no virtual time (and its timeout,
    measured on the clock, never runs out)."""

    def __enter__(self):
        c = CLOCK
        if c is not None and c.lead and c.fast:
            c.kids[_thread.get_ident()] = c.kids.get(_thread.get_ident(), 0) + 1

    def __exit__(self, *exc):
        c = CLOCK
        if c is not None and c.lead and c.fast:
            me = _thread.get_ident()
            if c.kids.get(me, 0) <= 1:
                c.kids.pop(me, None)
            else:
                c.kids[me] -= 1
        return False


def child() -> _Child:
    return _Child()


def hold():
    """An answer awaited from outside the clock (a sensor's reading asked of a daemon, which answers on a thread that
    reads its output, apart from the clock): under ``--fast`` the clock stands still until the returned ``release`` is
    called (once; later calls do nothing), as it does while a child process works, so the reading is taken at the time
    it was asked. Elsewhere a no-op."""
    c = CLOCK
    if c is None or not (c.lead and c.fast):
        return lambda: None
    with c.L:
        c.pending += 1
        c.moves += 1
    done = []

    def release() -> None:
        with c.L:
            if done:
                return
            done.append(1)
            c.pending -= 1
            c.moves += 1
            c._advance()
    return release


def sleep_until(at: float) -> None:
    left = at - time.time()
    if left > 0:
        time.sleep(left)


class _Waiter:
    __slots__ = ("lock", "deadline", "state", "key", "ident")

    def __init__(self, lock, deadline, key, ident):
        self.lock, self.deadline, self.state, self.key, self.ident = lock, deadline, "wait", key, ident


class Clock:
    lead = False
    fast = False

    def now(self) -> float:
        raise NotImplementedError

    def mono(self) -> float:
        raise NotImplementedError

    def tracks(self) -> bool:            # the calling thread's sleeps and waits are virtual
        return False

    def apart(self) -> None:
        pass

    def scale(self, seconds: float) -> float:   # (untracked threads, scaled clocks) a real wait for a virtual one
        return seconds


class Scaled(Clock):
    """Virtual time = start + speed × (real time since r0)."""

    def __init__(self, start: float, speed: float, r0: float, lead: bool):
        self.start, self.speed, self.r0, self.lead = start, speed, r0, lead
        self.mono0 = r0

    def now(self) -> float:
        return self.start + (_REAL["monotonic"]() - self.r0) * self.speed

    def mono(self) -> float:
        return self.mono0 + (_REAL["monotonic"]() - self.r0) * self.speed

    def scale(self, seconds: float) -> float:
        return seconds / self.speed


class Follower(Clock):
    """A child's: the lead's time from the shared file (or the environment, as it was when the child started)."""

    fast = True

    def __init__(self, path: str, start: float):
        self.mm = None
        self.fallback = float(os.environ.get(ENV_NOW) or start)
        try:
            with open(path, "rb") as f:
                self.mm = mmap.mmap(f.fileno(), 8, access=mmap.ACCESS_READ)
        except (OSError, ValueError):
            pass

    def now(self) -> float:
        if self.mm is not None:
            return struct.unpack_from("d", self.mm, 0)[0]
        return self.fallback

    def mono(self) -> float:
        return _REAL["monotonic"]()


class Fast(Clock):
    """The lead's clock under ``--fast``: it jumps to the next deadline when every counted thread waits on it."""

    lead = fast = True

    def __init__(self, start: float, path: str | None, say=None):
        self.t = float(start)
        self.start = self.t
        self.mono0 = 1_000_000.0                # (monotonic: any origin; this one is plainly not the machine's)
        self.L = _allocate()
        self.live: set[int] = set()             # the threads counted (busy unless waiting)
        self.apart_: set[int] = set()
        self.pending = 0                         # started, not yet running
        self.waits: dict[int, _Waiter] = {}      # thread → its wait
        self.by_lock: dict = {}                  # a Condition's waiter lock → its wait
        self.kids: dict[int, int] = {}           # threads waiting on a child (``child()``)
        self.seq = 0
        self.named: dict[str, int] = {}
        self.serial = os.environ.get(ENV_SERIAL) == "1"
        self.moves = 0                           # anything the clock saw happen (a stall is none for a while)
        self.jumps = 0
        self.stalls = 0
        self.say = say or (lambda s: print(f"vclock: {s}", file=sys.stderr, flush=True))
        self.stall_after = float(os.environ.get(ENV_STALL) or 5.0)
        self.mm = None
        if path:
            with open(path, "wb") as f:
                f.write(struct.pack("d", self.t))
            self._f = open(path, "r+b")         # noqa: SIM115  (kept open: the map)
            self.mm = mmap.mmap(self._f.fileno(), 8)
        self.live.add(threading.main_thread().ident)
        _thread.start_new_thread(self._watch, ())

    # -- reading

    def now(self) -> float:
        return self.t

    def mono(self) -> float:
        return self.mono0 + (self.t - self.start)

    def tracks(self) -> bool:
        me = _thread.get_ident()
        return me in self.live and me not in self.kids

    # -- threads

    def starting(self) -> None:
        with self.L:
            self.pending += 1
            self.moves += 1

    def started(self, ok: bool) -> None:        # (ok: it runs and is counted now; else its start failed)
        with self.L:
            self.pending -= 1
            self.moves += 1
            if ok:
                self.live.add(_thread.get_ident())
            self._advance()

    def ended(self) -> None:
        me = _thread.get_ident()
        with self.L:
            self.live.discard(me)
            self.apart_.discard(me)
            self.waits.pop(me, None)
            self.moves += 1
            self._advance()

    def apart(self) -> None:
        me = _thread.get_ident()
        with self.L:
            self.live.discard(me)
            self.apart_.add(me)
            self.moves += 1
            self._advance()

    # -- waiting

    def name(self, thread: threading.Thread) -> str:
        """(at its start, in the thread starting it) A name for ``thread`` the same in every replay: what it runs, on
        what, when, and how many such were started then before it. Ties between waits are broken by it, and its
        ``uuid4`` stream is seeded from it."""
        target = getattr(thread, "_target", None)
        what = getattr(target, "__qualname__", None) or type(thread).__qualname__
        on = ",".join(a if isinstance(a, str) else repr(a) if isinstance(a, int | float | bool) or a is None
                      else str(getattr(a, "name", None) or type(a).__name__) for a in tuple(thread._args)[:3])
        with self.L:
            key = f"{what}({on})@{self.t:.3f}"
            n = self.named[key] = self.named.get(key, 0) + 1
        return f"{key}#{n}"

    def enter(self, lock, timeout: float | None, key: str | None = None, at: float | None = None) -> _Waiter:
        me = _thread.get_ident()
        with self.L:
            self.seq += 1
            k = (key or _key(threading.current_thread()), self.seq)
            w = _Waiter(lock, at if at is not None else None if timeout is None else self.t + timeout, k, me)
            self.waits[me] = w
            self.by_lock[lock] = w
            self.moves += 1
            self._advance()
        return w

    def turn(self, key: str) -> None:
        """(serial) The calling thread's turn to start a child process: once nothing else is busy, the waiting starts
        by ``key`` (their command lines) in order, each after the one before it is done and all is quiet again."""
        if not self.serial or not self.tracks():
            return
        lock = _allocate()
        lock.acquire()
        w = self.enter(lock, None, key=f"~child {key}", at=self.t)   # (due now: no time passes)
        try:
            lock.acquire()
        finally:
            self.leave(w)

    def leave(self, w: _Waiter) -> None:
        with self.L:
            if self.waits.get(w.ident) is w:
                del self.waits[w.ident]
            self.by_lock.pop(w.lock, None)
            self.moves += 1

    def notified(self, lock) -> bool | None:
        """A Condition's notify reaching ``lock``: True to release it (it waits, now busy), False to pass it by (its
        wait timed out), None (not the clock's: a real waiter)."""
        with self.L:
            w = self.by_lock.get(lock)
            if w is None:
                return None
            if w.state != "wait":
                return False
            w.state = "notified"
            if self.waits.get(w.ident) is w:
                del self.waits[w.ident]
            self.moves += 1
            return True

    def _advance(self, forced: bool = False) -> None:
        """(self.L held) Nothing busy: the earliest deadline's waiter woken, the clock moved to it."""
        if not forced and (self.pending or len(self.waits) < len(self.live)):
            return
        best = None
        for w in self.waits.values():
            if w.deadline is not None and (best is None or (w.deadline, w.key) < (best.deadline, best.key)):
                best = w
        if best is None:
            return
        if best.deadline > self.t:
            self.t = best.deadline
            self.jumps += 1
            if self.mm is not None:
                struct.pack_into("d", self.mm, 0, self.t)
            os.environ[ENV_NOW] = repr(self.t)
        best.state = "timeout"
        del self.waits[best.ident]
        self.moves += 1
        best.lock.release()

    # -- stalls

    def _watch(self) -> None:
        seen, since, said = -1, _REAL["monotonic"](), set()
        while True:
            _REAL["sleep"](0.25)
            with self.L:
                moves, quiet = self.moves, not self.pending and len(self.waits) >= len(self.live)
                busy = [i for i in self.live if i not in self.waits]
            now = _REAL["monotonic"]()
            if moves != seen or quiet:
                seen, since = moves, now
                continue
            if now - since < self.stall_after:
                continue
            frames = sys._current_frames()
            names = {t.ident: t.name for t in threading.enumerate()}
            places = {i: _place(frames.get(i), i in self.kids) for i in busy}
            if places and all(p[1] for p in places.values()) and now - since < 60 * self.stall_after:
                continue                                    # a child at work: it takes no time (up to a point)
            what = "; ".join(f"{names.get(i, i)} at {places[i][0]}" for i in sorted(places, key=str))
            if what not in said:
                said.add(what)
                self.say(f"stalled {now - since:.0f}s with {len(busy)} busy (moving on, so not exact): {what}")
            with self.L:
                self.stalls += 1
                self._advance(forced=True)
            since = now


def _key(t: threading.Thread) -> str:
    return getattr(t, "_vclock_name", None) or ("main" if t is threading.main_thread() else t.name)


def _place(frame, child: bool = False) -> tuple[str, bool]:
    """Where a thread is (its innermost frame of ergostat's, or the innermost), and whether it waits on a child."""
    mine, inner = None, None
    f = frame
    while f is not None:
        fn = f.f_code.co_filename
        if inner is None:
            inner = f"{os.path.basename(fn)}:{f.f_lineno} {f.f_code.co_name}"
        if fn.endswith("subprocess.py"):
            child = True
        if mine is None and "ergostat" in fn and not fn.endswith("vclock.py"):
            mine = f"{fn.split('ergostat/', 1)[-1]}:{f.f_lineno} {f.f_code.co_name}"
        f = f.f_back
    return (f"{mine} ({inner})" if mine and mine != inner else inner or "?"), child


# ---- the patches


def _time() -> float:
    return CLOCK.now()


def _time_ns() -> int:
    return int(CLOCK.now() * 1e9)


def _monotonic() -> float:
    return CLOCK.mono()


def _monotonic_ns() -> int:
    return int(CLOCK.mono() * 1e9)


def _virtual_caller(depth: int = 2) -> bool:
    try:
        name = sys._getframe(depth).f_globals.get("__name__") or ""
    except ValueError:
        return True
    return not name.startswith(_REAL_SLEEPERS)


def _sleep(seconds: float) -> None:
    c = CLOCK
    if not c.fast:
        return _REAL["sleep"](c.scale(seconds) if _virtual_caller() else seconds)
    if not c.lead or not c.tracks() or not _virtual_caller():
        return _REAL["sleep"](seconds)
    if seconds <= 0:
        return _REAL["sleep"](0)
    lock = _allocate()
    lock.acquire()
    w = c.enter(lock, seconds)
    try:
        lock.acquire()
    finally:
        c.leave(w)


def _wait(self, timeout=None):
    c = CLOCK
    if not c.fast:
        return _real_wait(self, None if timeout is None else c.scale(timeout))
    if not c.lead or not c.tracks():
        return _real_wait(self, timeout)
    if timeout is not None and timeout <= 0:
        return _real_wait(self, 0)
    if not self._is_owned():
        raise RuntimeError("cannot wait on un-acquired lock")
    waiter = _allocate()
    waiter.acquire()
    self._waiters.append(waiter)
    w = c.enter(waiter, timeout)                 # (before the lock is let go: no notify can come before it is known)
    saved = self._release_save()
    got = False
    try:
        waiter.acquire()
        got = w.state == "notified"
        return got
    finally:
        c.leave(w)
        self._acquire_restore(saved)
        if not got:
            try:
                self._waiters.remove(waiter)
            except ValueError:
                pass


def _notify(self, n=1):
    c = CLOCK
    if not c.fast or not c.lead:
        return _real_notify(self, n)
    if not self._is_owned():
        raise RuntimeError("cannot notify on un-acquired lock")
    waiters = self._waiters
    while waiters and n > 0:
        waiter = waiters[0]
        take = c.notified(waiter)
        if take is not False:
            try:
                waiter.release()
            except RuntimeError:
                pass
            else:
                n -= 1
        try:
            waiters.remove(waiter)
        except ValueError:
            pass


def _start(self):
    c = CLOCK
    if not (c.fast and c.lead):
        return _real_start(self)
    run = self.run
    done = self._vclock_done = threading.Event()       # (join waits on it, on the clock)
    self._vclock_name = c.name(self)

    def counted():
        c.started(True)
        try:
            run()
        finally:
            done.set()
            c.ended()
    self.run = counted
    c.starting()
    try:
        _real_start(self)
    except BaseException:
        c.started(False)
        raise


def _join(self, timeout=None):
    c = CLOCK
    done = getattr(self, "_vclock_done", None)
    if done is not None and c.fast and c.lead and c.tracks():
        if not done.wait(timeout):
            return None
        timeout = None                                   # (it has finished its work: its end is a moment away)
    return _real_join(self, timeout)


def _shutdown():
    apart()                                              # (the interpreter's end waits outside the clock for the rest)
    return _real_shutdown()


def _localtime(secs=None):
    return _REAL["localtime"](CLOCK.now() if secs is None else secs)


def _gmtime(secs=None):
    return _REAL["gmtime"](CLOCK.now() if secs is None else secs)


def _strftime(fmt, t=None):
    return _REAL["strftime"](fmt, _REAL["localtime"](CLOCK.now()) if t is None else t)


def _ctime(secs=None):
    return _REAL["ctime"](CLOCK.now() if secs is None else secs)


def _asctime(t=None):
    return _REAL["asctime"](_REAL["localtime"](CLOCK.now()) if t is None else t)


class _SimpleQueue:
    """queue.SimpleQueue on the clock: the C one's blocking get waits outside it."""

    def __init__(self):
        import queue
        self._q = queue.Queue()

    def put(self, item, block=True, timeout=None):
        self._q.put(item)

    put_nowait = put

    def get(self, block=True, timeout=None):
        return self._q.get(block, timeout)

    def get_nowait(self):
        return self._q.get_nowait()

    def empty(self):
        return self._q.empty()

    def qsize(self):
        return self._q.qsize()


_rng = random.Random(0)
_rng_lock = _allocate()


_seed = [0]


def _uuid4():
    """Seeded: a counted thread's from its own stream (its name's), so threads racing do not change one another's."""
    c, t = CLOCK, threading.current_thread()
    if c is not None and c.lead and c.fast and _thread.get_ident() in c.live:
        rng = getattr(t, "_vclock_rng", None)
        if rng is None:
            rng = t._vclock_rng = random.Random(f"{_seed[0]}|{_key(t)}")
        return uuid.UUID(int=rng.getrandbits(128), version=4)
    with _rng_lock:
        return uuid.UUID(int=_rng.getrandbits(128), version=4)


_real_execute = subprocess.Popen._execute_child


def _execute_child(self, args, *rest, **kw):
    c = CLOCK
    if c is not None and c.lead and c.fast and c.serial:
        c.turn(args if isinstance(args, str) else " ".join(map(str, args)))
    return _real_execute(self, args, *rest, **kw)


def install(clock: Clock, seed: int | None = None) -> Clock:
    """Every clock of this process read from ``clock`` (see the module's docstring)."""
    global CLOCK
    import queue
    CLOCK = clock
    time.time, time.time_ns = _time, _time_ns
    time.monotonic, time.monotonic_ns = _monotonic, _monotonic_ns
    time.localtime, time.gmtime, time.strftime, time.ctime, time.asctime = _localtime, _gmtime, _strftime, _ctime, _asctime
    if clock.lead or not clock.fast:            # (a follower's sleeps and waits are real: budgets and pauses its own)
        time.sleep = _sleep
        threading.Condition.wait = _wait
        threading.Condition.notify = _notify
        threading._time = _monotonic
        queue.time = _monotonic
    if clock.lead and clock.fast:
        subprocess.Popen._execute_child = _execute_child
        threading.Thread.start = _start
        threading.Thread.join = _join
        threading._shutdown = _shutdown
        queue.SimpleQueue = _SimpleQueue
    if seed is not None:
        random.seed(seed)
        _rng.seed(seed)
        _seed[0] = seed
        uuid.uuid4 = _uuid4
    return clock


def uninstall() -> None:
    """Real time again (the tests')."""
    global CLOCK
    import queue
    for name, f in _REAL.items():
        setattr(time, name, f)
    threading.Condition.wait, threading.Condition.notify = _real_wait, _real_notify
    threading.Thread.start, threading.Thread.join = _real_start, _real_join
    threading._shutdown = _real_shutdown
    subprocess.Popen._execute_child = _real_execute
    threading._time = _REAL["monotonic"]
    queue.time = _REAL["monotonic"]
    import _queue
    queue.SimpleQueue = _queue.SimpleQueue
    uuid.uuid4 = _real_uuid4
    CLOCK = None


def from_env() -> Clock | None:
    """The clock ``ERGOSTAT_VCLOCK`` and its fellows describe, installed; None when it is not set (real time)."""
    path = os.environ.get(ENV)
    if not path or CLOCK is not None:
        return CLOCK
    start = float(os.environ.get(ENV_START) or 0.0)
    speed = os.environ.get(ENV_SPEED) or "fast"
    lead = os.environ.get(ENV_ROLE) == "lead"
    seed = os.environ.get(ENV_SEED)
    if lead:
        os.environ[ENV_ROLE] = "follow"           # (its children follow it)
    if speed == "fast":
        clock = Fast(start, path) if lead else Follower(path, start)
    else:
        clock = Scaled(start, float(speed), float(os.environ.get(ENV_R0) or _REAL["monotonic"]()), lead)
    if seed is not None:
        if not lead:                              # a child: its own stream, the same each time it is run so
            h = hashlib.sha256(f"{seed}|{' '.join(sys.argv)}|{clock.now():.6f}".encode()).hexdigest()
            seed = int(h[:16], 16)
        seed = int(seed)
    return install(clock, seed)
