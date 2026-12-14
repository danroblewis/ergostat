"""Event-based sampling (SPEC §9.3, *Started by a level* and *Put off*): a block run when a stock or an auxiliary has
moved by N since its last run began (send-on-delta), or crossed a level (level-crossing, with hysteresis), with a
heartbeat behind it; and ``after:``, each event's run put off (dead time), kept on the record, grown by ``backoff:``.
Driven here by the engine's own look with an injected clock: no sleeps, no runs started (``start`` is recorded)."""

import textwrap

import pytest

from ergostat import model as mdl
from ergostat.library import bounds
from ergostat.spec import read
from ergostat.spec import triggers as tr
from ergostat.spec.engine import Engine
from ergostat.store import Project

BASE = """
name: t
materializations:
  ticket:
    query: key.startswith('ticket/')
    fields:
      state:
        values: [open, done]
    events:
      opened:
        when: type == 'ticket.opened'
        state: set('open')
stocks:
  backlog:
    sensor: {materialization: ticket, state: open, every: 1m}
  disk:
    sensor: {run: echo 1, every: 1m}
flows:
  done:
    from: backlog
blocks:
"""


def model(blocks: str, tmp_path, base: str = BASE):
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(base) + textwrap.indent(textwrap.dedent(blocks), "  "))
    return tmp_path


def problems(blocks: str, tmp_path, base: str = BASE):
    _, probs = read(model(blocks, tmp_path, base) / "ergostat.yaml")
    return [(p.code, p.message) for p in probs if p.level == "error" or p.code in ("trigger-no-emits",)]


class Clock:
    def __init__(self, t: float = 1_000_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


def engine(tmp_path, blocks: str, clock: Clock, base: str = BASE):
    model(blocks, tmp_path, base)
    p = Project(mdl.load(tmp_path))
    e = Engine(p, say=lambda s: None)
    e.triggers.clock = clock
    started: list[tuple] = []

    def start(b, why, extra=None, cause=None):
        started.append((b.name, why, extra or {}, cause))
        e.p.events.add("agent.started", item=b.name, source="ergostat", causedby=cause,
                       data={"trigger": why, **({"event_seq": extra["event"]["seq"]} if extra and "event" in extra
                                                else {}), **{k: extra[k] for k in ("level", "delay") if k in (extra or {})}})
        return True
    e.start = start
    return p, e, started


LEVEL = """
draft:
  type: program
  on: {stock: backlog, rises-by: 10, at-most: 10m, emits: [ticket.drafted]}
  run: "true"
"""


def test_fires_at_n_not_before(tmp_path):
    clock = Clock()
    _, e, started = engine(tmp_path, LEVEL, clock)
    e.signals["stock.backlog"] = 3.0
    e.triggers.timed()                                   # first sight: the base, nothing run
    for v in (5, 8, 12.9):
        e.signals["stock.backlog"] = float(v)
        clock.t += 1
        e.triggers.timed()
    assert started == [], "moved by 9.9, not 10: nothing"
    e.signals["stock.backlog"] = 13.0
    e.triggers.timed()
    assert [(n, w) for n, w, *_ in started] == [("draft", "level")]
    assert started[0][2]["level"] == {"of": "stock.backlog", "value": 13.0, "from": 3.0, "why": "level"}
    e.triggers.timed()
    assert len(started) == 1, "its base is now 13: not again until 23"
    e.signals["stock.backlog"] = 23.0
    e.triggers.timed()
    assert len(started) == 2


def test_falls_by_counts_down(tmp_path):
    clock = Clock()
    _, e, started = engine(tmp_path, LEVEL.replace("rises-by", "falls-by"), clock)
    e.signals["stock.backlog"] = 30.0
    e.triggers.timed()
    e.signals["stock.backlog"] = 40.0
    e.triggers.timed()
    assert not started, "a rise is not a fall"
    e.signals["stock.backlog"] = 20.0
    e.triggers.timed()
    assert [w for _, w, *_ in started] == ["level"]


def test_the_heartbeat_fires_on_a_trickle(tmp_path):
    clock = Clock()
    _, e, started = engine(tmp_path, LEVEL, clock)
    e.signals["stock.backlog"] = 0.0
    e.triggers.timed()
    e.signals["stock.backlog"] = 2.0                     # a trickle: never 10
    clock.t += 599
    e.triggers.timed()
    assert not started, "not yet 10 minutes"
    clock.t += 1
    e.triggers.timed()
    assert [w for _, w, *_ in started] == ["heartbeat"], "moved, not by 10, and 10 minutes: run anyway"
    clock.t += 600
    e.triggers.timed()
    assert len(started) == 1, "not moved since: the heartbeat does not run it"


def test_nothing_fires_when_nothing_moved(tmp_path):
    clock = Clock()
    _, e, started = engine(tmp_path, LEVEL, clock)
    e.signals["stock.backlog"] = 4.0
    for _ in range(50):
        clock.t += 3600
        e.triggers.timed()
    assert started == [], "a level that never moves runs nothing, heartbeat or not"


def test_a_crossing_runs_once_per_crossing_with_hysteresis(tmp_path):
    clock = Clock()
    blocks = """
    clean:
      type: program
      on: {stock: disk, crosses: 80, direction: up, until: 70, emits: [disk.cleaned]}
      run: "true"
    """
    _, e, started = engine(tmp_path, blocks, clock)
    for v in (50, 79, 81, 79.5, 80.5, 79, 81, 69, 85):
        e.signals["stock.disk"] = float(v)
        e.triggers.timed()
    assert [x[2]["level"]["value"] for x in started] == [81.0, 85.0], \
        "wavering about 80 runs it once: re-armed only back under 70"


def test_crossing_without_hysteresis_is_refused(tmp_path):
    got = problems("""
    clean:
      type: program
      on: {stock: disk, crosses: 80, direction: up, emits: [disk.cleaned]}
      run: "true"
    """, tmp_path)
    assert any(c == "trigger-chatters" for c, _ in got)
    ok = problems("""
    clean:
      type: program
      on: {stock: disk, crosses: 80, direction: up, deadband: 5, emits: [disk.cleaned]}
      run: "true"
    """, tmp_path)
    assert not [c for c, _ in ok if c != "trigger-no-emits"]


def test_level_forms_refused_when_wrong(tmp_path):
    for on, code in (("{stock: nope, rises-by: 3}", "unknown-ref"),
                     ("{stock: backlog, rises-by: 0}", "bad-number"),
                     ("{stock: backlog, rises-by: 3, falls-by: 2}", "bad-trigger"),
                     ("{stock: backlog, rises-by: 3, event: x.y}", "bad-trigger"),
                     ("{stock: backlog, crosses: 3, direction: up, until: 9}", "bad-trigger"),
                     ("{event: x.y, backoff: {factor: 2}}", "bad-trigger"),
                     ("{event: x.y, after: 1m, backoff: {factor: 1}}", "bad-number"),
                     ("{event: x.y, rises-by: 3}", "bad-trigger")):
        got = problems(f"""
        b:
          type: program
          on: {on}
          run: "true"
        """, tmp_path)
        assert any(c == code for c, _ in got), (on, got)


DELAYED = """
retry:
  type: program
  on: {event: build.failed, after: 2m, backoff: {factor: 2, cap: 10m}, emits: [build.retried]}
  run: "true"
"""


def test_a_delay_runs_after_its_wait_and_survives_a_restart(tmp_path):
    clock = Clock()
    p, e, started = engine(tmp_path, DELAYED, clock)
    e.triggers.look()                                    # (its cursor: from now)
    ev = p.events.add("build.failed", item="build/1", source="ci")
    clock.t = ev["time"] + 1
    e.triggers.look()
    e.triggers.timed()
    assert not started, "put off, not run"
    delayed = p.events.query(n=None, item="retry", type="trigger.delayed")
    assert len(delayed) == 1 and delayed[0]["causedby"] == ev["id"] and delayed[0]["data"]["after"] == 120.0
    e.close()
    clock.t = ev["time"] + 121                           # ergostat stopped and started again: the wait was kept
    p2, e2, started2 = engine(tmp_path, DELAYED, clock)
    e2.triggers.look()
    e2.triggers.timed()
    assert [(n, w, c) for n, w, _, c in started2] == [("retry", "delay", ev["id"])]
    assert started2[0][2]["delay"]["after"] == 120.0
    e2.triggers.timed()
    e2.triggers.look()
    assert len(started2) == 1, "nothing twice"
    e2.close()
    p3, e3, started3 = engine(tmp_path, DELAYED, clock)
    e3.triggers.look()
    e3.triggers.timed()
    assert not started3, "run once: not again after another restart"
    e3.close()


def test_backoff_grows_and_caps(tmp_path):
    clock = Clock()
    p, e, _ = engine(tmp_path, DELAYED, clock)
    e.triggers.look()
    waits = []
    for i in range(6):
        ev = p.events.add("build.failed", item="build/1", source="ci")
        clock.t = ev["time"]
        e.triggers.look()
        waits.append(p.events.query(n=1, item="retry", type="trigger.delayed")[0]["data"]["after"])
        clock.t += waits[-1]
        e.triggers.timed()                               # (its retry runs, and fails again: the next event)
    assert waits == [120.0, 240.0, 480.0, 600.0, 600.0, 600.0], "doubled each time, at most its cap"
    other = p.events.add("build.failed", item="build/2", source="ci")
    clock.t = other["time"]
    e.triggers.look()
    assert p.events.query(n=1, item="retry", type="trigger.delayed")[0]["data"]["after"] == 120.0, "its own item"
    e.close()


def test_a_cycle_through_a_level_trigger_is_refused(tmp_path):
    got = problems("""
    opener:
      type: program
      on: {stock: backlog, rises-by: 5, emits: [ticket.opened]}
      run: "true"
    """, tmp_path)
    assert any(c == "trigger-loop" for c, _ in got), got
    two = problems("""
    a:
      type: program
      on: {stock: backlog, rises-by: 5, emits: [build.failed]}
      run: "true"
    b:
      type: program
      on: {event: build.failed, after: 1m, emits: [ticket.opened]}
      run: "true"
    """, tmp_path)
    assert any(c == "trigger-loop" and ("a → b → a" in m or "b → a → b" in m) for c, m in two), two


def test_a_run_that_takes_items_out_of_the_count_it_rises_on_is_no_cycle(tmp_path):
    base = BASE.replace("""        state: set('open')
""", """        state: set('open')
      closed:
        when: type == 'ticket.closed'
        state: set('done')
""")
    got = problems("""
    closer:
      type: program
      on: {stock: backlog, rises-by: 5, emits: [ticket.closed]}
      run: "true"
    """, tmp_path, base)
    assert not [c for c, _ in got if c == "trigger-loop"], "its runs lower what raised it: a feedback loop, not a cycle"
    got = problems("""
    closer:
      type: program
      on: {stock: backlog, falls-by: 5, emits: [ticket.closed]}
      run: "true"
    """, tmp_path, base)
    assert [c for c, _ in got if c == "trigger-loop"], "on a fall, what lowers it starts it again"


def test_the_breaker_trips_a_level_trigger(tmp_path):
    clock = Clock()
    p, e, started = engine(tmp_path, LEVEL.replace("emits: [ticket.drafted]", "emits: [ticket.drafted], most: 3"), clock)
    e.signals["stock.backlog"] = 0.0
    e.triggers.timed()
    for i in range(1, 8):
        e.signals["stock.backlog"] = 10.0 * i
        clock.t += 1
        e.triggers.timed()
    assert len(started) == 3, "three runs in a minute, then its breaker"
    assert p.events.query(n=None, item="draft", type="trigger.tripped")
    e.close()


def test_a_level_run_carries_the_chain_of_the_events_it_counts(tmp_path):
    clock = Clock()
    p, e, started = engine(tmp_path, LEVEL, clock)
    run = p.events.add("agent.started", item="other", source="ergostat", data={"depth": tr.DEPTH, "chain": ["other"]})
    p.events.add("ticket.opened", item="ticket/1", source="x", causedby=run["id"])
    e.signals["stock.backlog"] = 0.0
    e.triggers.timed()
    e.signals["stock.backlog"] = 10.0
    e.triggers.timed()
    assert not started, f"{tr.DEPTH} triggered runs in a row led to it: stopped"
    assert p.events.query(n=None, item="draft", type="trigger.stopped")
    e.close()


WATCH = """
template: watch
params:
  beat: {type: duration, default: 1h}
stocks:
  waiting:
    unit: items
    sensor: {run: "echo 1", every: 5m}
blocks:
  watcher:
    type: program
    run: "true"
    on: {stock: waiting, rises-by: 5, at-most: "${beat}"}
  later:
    type: program
    run: "true"
    every: 10m
"""


def untrusted(tmp_path, uses: dict):
    import json
    (tmp_path / "lib").mkdir(exist_ok=True)
    (tmp_path / "lib" / "late.yaml").unlink(missing_ok=True)
    (tmp_path / "lib" / "watch.yaml").write_text(textwrap.dedent(WATCH))
    (tmp_path / "ergostat.yaml").write_text("name: t\nlibrary:\n  - {folder: lib, untrusted: true}\nuses: "
                                            + json.dumps(uses) + "\n")
    return tmp_path


def test_an_untrusted_part_is_bounded(tmp_path, monkeypatch):
    from ergostat.library import trust
    monkeypatch.setattr(trust, "refused", lambda *a: None)   # (the allowlist's first line taken away: the bounds shown)
    def codes(uses):
        _, probs = read(untrusted(tmp_path, uses) / "ergostat.yaml")
        return [(p.code, p.message) for p in probs if p.level == "error"]
    assert codes({"w": {"use": "watch"}}) == [], "a level trigger is allowed, its heartbeat the default hour"
    got = codes({"w": {"use": "watch", "with": {"beat": "1m"}}})
    assert any(c == bounds.CODE and "at-most" in m for c, m in got), got
    (tmp_path / "lib" / "late.yaml").write_text("template: late\nblocks:\n  later:\n    type: program\n    run: 'true'\n"
                                              "    on: {event: x.y, after: 10m}\n")
    _, probs = read(tmp_path / "ergostat.yaml")
    (tmp_path / "ergostat.yaml").write_text("name: t\nlibrary:\n  - {folder: lib, untrusted: true}\nuses: {l: {use: late}}\n")
    got = [(p.code, p.message) for p in read(tmp_path / "ergostat.yaml")[1] if p.level == "error"]
    assert any(c == bounds.CODE and "never started by an event" in m for c, m in got), got
    clock = Clock()
    p = Project(mdl.load(untrusted(tmp_path, {"w": {"use": "watch"}})))
    e = Engine(p, say=lambda s: None)
    e.triggers.clock = clock
    started = []
    e.start = lambda b, why, extra=None, cause=None: started.append(clock.t) or True
    name = next(n for n in e.spec.blocks if n.endswith("watcher"))
    stock = e.spec.blocks[name].on.level.of
    e.signals[str(stock)] = 0.0
    e.triggers.timed()
    for i in range(1, 30):
        e.signals[str(stock)] = 5.0 * i
        clock.t += 60
        e.triggers.timed()
    assert len(started) == 5 and all(b - a >= bounds.UNTRUSTED_EVERY for a, b in zip(started, started[1:])), \
        "moved by 5 each minute: run no more often than the untrusted floor"
    e.close()


def test_explain_says_each_trigger_in_a_sentence(tmp_path):
    from ergostat.spec.explain import trigger_words
    spec, _ = read(model(LEVEL + DELAYED + """
clean:
  type: program
  on: {stock: disk, crosses: 80, direction: up, until: 70}
  run: "true"
""", tmp_path) / "ergostat.yaml")
    assert trigger_words(spec, spec.blocks["draft"]) == (
        "when stock backlog has risen by 10 since its last run began, and at most 10 minutes apart while it moves "
        "at all; backlog is counted from events (materialization ticket), so it is seen as they are recorded")
    assert "2 minutes after each build.failed event" in trigger_words(spec, spec.blocks["retry"])
    assert "doubled for the same item again, at most 10 minutes" in trigger_words(spec, spec.blocks["retry"])
    w = trigger_words(spec, spec.blocks["clean"])
    assert "rises past 80" in w and "back under 70" in w and "read every 1 minute" in w


def test_the_blocks_view_draws_a_sampler_and_a_dead_time(tmp_path):
    from ergostat import blockdiagram as bd
    model(LEVEL + """
draft2:
  type: program
  on: {stock: backlog, rises-by: 3}
  run: "true"
  out: flow.done
""" + DELAYED, tmp_path)
    m = mdl.load(tmp_path)
    got = bd.diagram(m)
    nodes = {n["id"]: n for n in got["nodes"]}
    s = nodes["evs:draft2"]
    assert s["role"] == "sampler" and s["fn"]["name"] == "Δ = 3" and "send-on-delta" in s["fn"]["kind"]
    edges = got["edges"]
    assert any(e["source"] == "evs:draft2" and e["target"] == "blk:draft2" for e in edges)
    assert any(e["target"] == "evs:draft2" for e in edges), "the level is wired into its sampler"
    assert nodes["dly:retry"]["fn"]["expr"] == "e^(−sτ)" and nodes["dly:retry"]["role"] == "delay"
    assert any(e["source"] == "evs:retry" and e["target"] == "dly:retry" for e in edges)
    assert any(e["source"] == "dly:retry" and e["target"] == "blk:retry" for e in edges)


def test_a_block_waiting_for_its_level_is_waiting_not_stuck(tmp_path):
    from types import SimpleNamespace

    from ergostat import stuck
    spec, _ = read(model(LEVEL, tmp_path) / "ergostat.yaml")
    got = stuck.block_step(None, {"agents": {}}, SimpleNamespace(agents={}), spec, "draft", 0.0, None)
    assert got["stuck"] is False and got["says"].startswith("the draft is waiting: it runs when stock backlog has risen")
