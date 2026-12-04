"""The virtual clock a replay runs on (ergostat/vclock.py): sleeps, waits and child processes read one clock, which
jumps when nothing works (fast) or runs X times real time (scaled). Each case runs in a process of its own, as a
replay does: the clock is installed at ergostat's import from the environment."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
import time

START = 1_790_000_000.0


def run(code: str, speed: str = "fast", tmp=None, seed: str | None = "1", timeout: float = 60,
        serial: bool = False) -> tuple[dict, float]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("ERGOSTAT_VCLOCK")}
    env["ERGOSTAT_VCLOCK_SERIAL"] = "1" if serial else "0"
    env.update({"ERGOSTAT_VCLOCK": str(tmp / "clock"), "ERGOSTAT_VCLOCK_ROLE": "lead",
                "ERGOSTAT_VCLOCK_START": repr(START), "ERGOSTAT_VCLOCK_SPEED": speed,
                "ERGOSTAT_VCLOCK_R0": repr(time.monotonic())})
    if seed is not None:
        env["ERGOSTAT_VCLOCK_SEED"] = seed
    began = time.monotonic()
    p = subprocess.run([sys.executable, "-c", "import ergostat, json, sys, time, threading, queue\n" + textwrap.dedent(code)],
                       env=env, capture_output=True, text=True, timeout=timeout)
    took = time.monotonic() - began
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout.strip().splitlines()[-1]), took


def test_sleeps_jump_in_order_and_take_no_real_time(tmp_path):
    got, took = run("""
        out = []
        def nap(name, s):
            time.sleep(s)
            out.append((name, time.time() - 1_790_000_000.0))
        ts = [threading.Thread(target=nap, args=(n, s)) for n, s in (("hour", 3600), ("minute", 60), ("day", 86400))]
        for t in ts: t.start()
        time.sleep(7200)
        out.append(("main", time.time() - 1_790_000_000.0))
        ts[2].join(100)                             # (still asleep: the join times out on the clock)
        out.append(("joined", time.time() - 1_790_000_000.0, ts[2].is_alive()))
        for t in ts: t.join()
        out.append(("all", time.time() - 1_790_000_000.0))
        late = threading.Thread(target=time.sleep, args=(50,))      # not a daemon: the interpreter's end waits for it
        late.start()
        print(json.dumps({"out": out}))
    """, tmp=tmp_path)
    assert got["out"] == [["minute", 60.0], ["hour", 3600.0], ["main", 7200.0], ["joined", 7300.0, True],
                          ["day", 86400.0], ["all", 86400.0]]
    assert took < 4                                 # (a day: the interpreter's start is most of it; a stall is 5 s)


def test_waits_time_out_and_are_woken_on_the_clock(tmp_path):
    got, _ = run("""
        T0 = 1_790_000_000.0
        ev, q, out = threading.Event(), queue.Queue(), {}
        def later():
            time.sleep(30)
            ev.set()
            time.sleep(30)
            q.put("x")
        threading.Thread(target=later).start()
        out["unset"] = [threading.Event().wait(5), time.time() - T0]       # times out at 5 s
        out["set"] = [ev.wait(1000), time.time() - T0]                     # woken at 30 s
        out["got"] = [q.get(timeout=1000), time.time() - T0]               # at 60 s
        try:
            q.get(timeout=15)
        except queue.Empty:
            out["empty"] = time.time() - T0                                 # 75 s
        c = threading.Condition()
        with c:
            out["wait_for"] = [c.wait_for(lambda: False, timeout=20), time.time() - T0]   # 95 s
        fired = []
        t = threading.Timer(100, lambda: fired.append(time.time() - T0))
        t.start(); t.join()
        out["timer"] = fired[0]
        print(json.dumps(out))
    """, tmp=tmp_path)
    assert got == {"unset": [False, 5.0], "set": [True, 30.0], "got": ["x", 60.0], "empty": 75.0,
                   "wait_for": [False, 95.0], "timer": 195.0}


def test_strftime_and_localtime_read_the_clock(tmp_path):
    got, _ = run("""
        print(json.dumps({"now": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), "ns": time.time_ns() // 10**9}))
    """, tmp=tmp_path)
    assert got == {"now": "2026-09-21 14:13:20", "ns": 1_790_000_000}


def test_a_child_reads_the_lead_clock_and_takes_no_time(tmp_path):
    got, _ = run("""
        import subprocess
        from ergostat import vclock
        child = [sys.executable, "-c", "import ergostat, time; print(time.time())"]
        time.sleep(100)
        first = float(subprocess.run(child, capture_output=True, text=True).stdout)
        p = subprocess.Popen([sys.executable, "-c", "import ergostat, time; time.sleep(0.5); print(time.time())"],
                             stdout=subprocess.PIPE, text=True)
        ticks = []
        def tick():                     # another thread's beat: it must not move the clock while the child runs
            for _ in range(50):
                time.sleep(1)
        threading.Thread(target=tick, daemon=True).start()
        with vclock.child():
            while p.poll() is None:
                time.sleep(0.05)
        second = float(p.stdout.read())
        print(json.dumps({"first": first - 1_790_000_000.0, "second": second - 1_790_000_000.0,
                          "after": time.time() - 1_790_000_000.0}))
    """, tmp=tmp_path)
    assert got["first"] == 100.0                     # the child read the lead's time
    assert got["second"] == 100.0                    # and while it ran (half a real second) none passed
    assert got["after"] == 100.0


def test_serial_children_run_one_at_a_time_in_the_order_of_their_command_lines(tmp_path):
    code = """
        import subprocess
        spans = {}
        def one(name):              # (a child's monotonic clock is the machine's)
            out = subprocess.run([sys.executable, "-c", f"import ergostat, time; a = time.monotonic(); time.sleep(0.3); "
                                  f"print(a, time.monotonic())  # {name}"], capture_output=True, text=True).stdout
            spans[name] = tuple(map(float, out.split()))
        ts = [threading.Thread(target=one, args=(n,)) for n in ("c", "a", "b")]
        for t in ts: t.start()
        for t in ts: t.join()
        order = sorted(spans, key=lambda n: spans[n][0])
        apart = all(spans[x][1] <= spans[y][0] for x, y in zip(order, order[1:]))
        print(json.dumps({"order": sorted(spans, key=lambda n: spans[n][1]), "apart": apart}))
    """
    got, _ = run(code, tmp=tmp_path, serial=True)
    assert got == {"order": ["a", "b", "c"], "apart": True}


def test_scaled_runs_x_times_real_time(tmp_path):
    got, took = run("""
        a = time.time(); time.sleep(20); b = time.time()
        e = threading.Event(); e.wait(20); c = time.time()
        print(json.dumps({"slept": b - a, "waited": c - b, "start": a - 1_790_000_000.0}))
    """, speed="100", tmp=tmp_path)
    assert 19.5 <= got["slept"] < 40 and 19.5 <= got["waited"] < 40
    assert 0 <= got["start"] < 60                     # (from the start, at 100 times the interpreter's start)
    assert took < 15


def test_the_same_seed_makes_the_same_choices(tmp_path):
    code = """
        import random, uuid
        print(json.dumps({"r": random.random(), "u": str(uuid.uuid4())}))
    """
    a, _ = run(code, tmp=tmp_path)
    b, _ = run(code, tmp=tmp_path)
    c, _ = run(code, tmp=tmp_path, seed="2")
    assert a == b != c


def test_without_the_variable_time_is_real():
    p = subprocess.run([sys.executable, "-c", "import ergostat, time; from ergostat import vclock; "
                                              "print(vclock.installed(), abs(time.time() - vclock.real_time()) < 1)"],
                       env={k: v for k, v in os.environ.items() if not k.startswith("ERGOSTAT_VCLOCK")},
                       capture_output=True, text=True, check=True)
    assert p.stdout.split() == ["False", "True"]


def test_a_held_answer_keeps_the_clock_still_until_it_comes(tmp_path):
    """A sensor's reading asked of a daemon is answered on a thread apart from the clock (it reads the daemon's pipe):
    held (vclock.hold), the clock stands still until the answer, so the reading is taken at the time it was asked and
    a sleep due later waits for it; a second release does nothing."""
    got, _ = run("""
        from ergostat import vclock
        T0, out = 1_790_000_000.0, []
        release = vclock.hold()
        def answer():
            vclock.apart()
            vclock._REAL["sleep"](0.3)
            out.append(("answered", time.time() - T0))
            release()
            release()
        threading.Thread(target=answer).start()
        time.sleep(10)
        out.append(("slept", time.time() - T0))
        time.sleep(5)
        out.append(("again", time.time() - T0))
        print(json.dumps({"out": out}))
    """, tmp=tmp_path)
    assert got["out"] == [["answered", 0.0], ["slept", 10.0], ["again", 15.0]]
