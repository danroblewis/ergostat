"""A pool read from a stock (SPEC §9.5) acts on the stock's last reading (sample-and-hold): a block that must take an
exact number over-selects while the stock lags its own runs. ``pool: {now: stock.S, most: N, exact: true}`` counts S's
items again before each lease, so it takes exactly as many as S says are still wanted."""

import json
import textwrap
import time

from ergostat import model as mdl
from ergostat.leases import TAKEN
from ergostat.spec.engine import Engine
from ergostat.store import Project

MODEL = """
name: elect
materializations:
  slot:
    query: type.startswith('slot.')
    fields:
      state:
        values: [open, filled]
    events:
      opened: {when: "type == 'slot.opened'", state: "set('open')"}
      filled: {when: "type == 'slot.filled'", state: "set('filled')"}
  cand:
    query: type.startswith('cand.')
    fields:
      state:
        values: [scored, elected]
    events:
      scored: {when: "type == 'cand.scored'", state: "set('scored')"}
      elected: {when: "type == 'cand.elected'", state: "set('elected')"}
stocks:
  open-slots:
    sensor: {materialization: slot, state: open, every: 1h}
blocks:
  elect:
    type: program
    takes: {materialization: cand, at: scored}
    pool: {now: stock.open-slots, most: 10EXACT}
    run: RUN
"""

RUN = ('n=${ERGOSTAT_ITEM#cand/}; echo "{\\"event\\": \\"slot.filled\\", \\"item\\": \\"slot/$n\\"}"; '
       'echo "{\\"event\\": \\"cand.elected\\"}"')


def project(tmp_path, exact: bool) -> Project:
    text = textwrap.dedent(MODEL).replace("RUN", json.dumps(RUN)).replace("EXACT", ", exact: true" if exact else "")
    (tmp_path / "ergostat.yaml").write_text(text)
    return Project(mdl.load(tmp_path))


def elected(p, slots=4, cands=10, settle=3.0) -> int:
    for i in range(1, slots + 1):
        p.events.add("slot.opened", item=f"slot/{i}", source="t")
    for i in range(1, cands + 1):
        p.events.add("cand.scored", item=f"cand/{i}", source="t")
    e = Engine(p, say=lambda s: None)
    e.start_all()
    try:
        end = time.time() + settle
        while time.time() < end:
            time.sleep(0.1)
    finally:
        e.close()
    return len(p.events.query(n=None, type=TAKEN))


def test_exact_takes_as_many_as_the_stock_wants(tmp_path):
    assert elected(project(tmp_path, True)) == 4


def held_pool(p) -> int:
    """The block's pool once its runs have filled every slot, the stock last read (4) before they did: the dispatcher's
    own reading of it, with no run and no pass (so no timing): what it would take again now."""
    for i in range(1, 5):
        p.events.add("slot.opened", item=f"slot/{i}", source="t")
        p.events.add("slot.filled", item=f"slot/{i}", source="t")
    e = Engine(p, say=lambda s: None)
    try:
        e.signals["stock.open-slots"] = 4.0               # the reading taken before the runs: held (every: 1h)
        e.measured = True
        return e.dispatch.pool_now(p.model.spec.blocks["elect"])
    finally:
        e.close()


def test_sample_and_hold_over_selects(tmp_path):
    assert held_pool(project(tmp_path, False)) == 4, "the last reading (4) held after the runs filled the slots"


def test_exact_counts_again_where_the_held_reading_over_selects(tmp_path):
    assert held_pool(project(tmp_path, True)) == 0, "exact: counted again, none still wanted"


def test_exact_needs_a_stock_that_counts_items(tmp_path):
    text = textwrap.dedent(MODEL).replace("RUN", json.dumps(RUN)).replace("EXACT", ", exact: true").replace(
        "sensor: {materialization: slot, state: open, every: 1h}", "sensor: {run: echo 4, every: 1h}")
    (tmp_path / "ergostat.yaml").write_text(text)
    from ergostat import spec as sp
    _, problems = sp.read(tmp_path / "ergostat.yaml", extremes=False)
    assert "pool-exact-uncounted" in [x.code for x in problems if x.level == "error"]
