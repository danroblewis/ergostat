"""A copy of examples/aws-sim for the hierarchical views (docs/proposals/hierarchical-views.md): the example's model with
modelling's AI off, plus what a run of it grows and the owner adds:

- the owner's ``session`` projection and the chain modelling drafts of it (chaindraft.draft's shape: a system
  ``sessions``, a stock per state where sessions wait, a flow per move, each ``inferred``-free as accepted), with two
  goals: ``sessions-running-held`` (made stuck by ``readings``: far past its setpoint, nothing acting for it) and
  ``sessions-failing-low`` (met);
- a system ``review`` within ``sessions``, with a goal ``reviews-waiting-held``, two levels below the top (stuck too);
- the owner's own top-level stock ``backlog`` and goal ``backlog-low`` (met), so the top level is not transparent.

``build(dest)`` writes the project into ``dest`` (no simulator is copied: nothing here starts a daemon) and returns it;
``readings(p)`` records the readings that make the two goals stuck and the others met."""

from __future__ import annotations

import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
EXAMPLE = ROOT / "examples" / "aws-sim" / "ergostat.example.yaml"

MORE = """
projections:
  session:
    query: key.startswith('session/')
    fields:
      state: {values: [running, ran, failed, lost]}
      role: text
    events:
      started: {when: "type == 'session.started'", '...': data, state: set('running')}
      ran: {when: "type == 'session.ran'", '...': data, state: set('ran')}
      failed: {when: "type == 'session.failed'", '...': data, state: set('failed')}

systems:
  sessions:
    description: "the sessions of projection session, as stocks and flows: the states where they wait and the moves between them"
  review:
    within: sessions
    description: the sessions waiting for the owner's review

stocks:
  backlog:
    unit: items
    description: the owner's own backlog, read by hand
    sensor: {manual: true}
  sessions-running:
    unit: sessions
    system: sessions
    description: sessions in running, counted from the record
    sensor: {projection: session, state: running}
  reviews-waiting:
    unit: sessions
    system: review
    description: sessions waiting for review
    sensor: {manual: true}

flows:
  backlog-done:
    from: backlog
    description: the owner's backlog worked off
  sessions-arrived:
    to: sessions-running
    system: sessions
    description: sessions arriving in running, from outside the boundary
    sensor: {projection: session, entering: running, from: outside}
  sessions-running-to-ran:
    from: sessions-running
    system: sessions
    description: sessions leaving the boundary from running into ran, where they leave
    driven-by: +stock.sessions-running
    sensor: {projection: session, entering: ran, from: running}
  sessions-running-to-failed:
    from: sessions-running
    system: sessions
    description: sessions leaving the boundary from running into failed, where they leave
    driven-by: +stock.sessions-running
    sensor: {projection: session, entering: failed, from: running}
  reviews-done:
    from: reviews-waiting
    system: review
    description: reviews done

goals:
  backlog-low:
    stock: backlog
    hold: "<= 20"
    description: the owner's backlog at most 20
  sessions-running-held:
    stock: sessions-running
    hold: "<= 3"
    system: sessions
    description: sessions running at once, at most 3
  sessions-failing-low:
    flow: sessions-running-to-failed
    hold: "<= 5"
    system: sessions
    description: sessions failing, at most 5 an hour
  reviews-waiting-held:
    stock: reviews-waiting
    hold: "<= 2"
    system: review
    description: sessions waiting for review, at most 2
"""


def text() -> str:
    base = EXAMPLE.read_text().replace("ai: true", "ai: false")
    return base + MORE


def build(dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "ergostat.yaml").write_text(text())
    return dest


def readings(p, stuck: bool = True) -> None:
    """What each sensor read the last 20 s: the backlog at 5 (met), no session failing (met); with ``stuck``, ten
    sessions running and five reviews waiting, both far past their setpoints with nothing acting for them (stuck)."""
    now = time.time()
    spec = p.model.spec
    values = {("stock", "backlog"): 5.0, ("stock", "sessions-running"): 10.0 if stuck else 1.0,
              ("stock", "reviews-waiting"): 5.0 if stuck else 1.0, ("flow", "sessions-running-to-failed"): 0.0}
    for (kind, name), v in values.items():
        part = (spec.stocks if kind == "stock" else spec.flows)[name]
        for s in part.sensors.values():
            for i in range(3):
                p.measurements.add(s.series, v, now - 20 + 5 * i)
