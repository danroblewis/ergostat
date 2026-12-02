"""The item index's readers (spec/itemindex.py ``_reading``, ``snapshot``): each reads on its own connection in one read
transaction, never waiting for the index's lock (held by the engine's fold, or a write), and sees a fold whole or not
at all; a page's GET (``may_lag``) reads what is folded when another thread is folding, never waiting to fold it."""

import textwrap
import threading
import time

import pytest

from ergostat import model as mdl
from ergostat.spec import itemindex
from ergostat.spec import items as its
from ergostat.store import Project

MODEL = """
projections:
  flag:
    query: key.startswith('flag/')
    fields:
      state:
        values: [asked, researching, shipped]
    events:
      flag-researching:
        when: type == 'flag.researching'
        state: set('researching')
      flag-shipped:
        when: type == 'flag.shipped'
        state: set('shipped')
      other:
        when: true
        '...': data
"""


@pytest.fixture
def p(tmp_path) -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL))
    p = Project(mdl.load(tmp_path))
    now = time.time()
    for i in range(20):
        p.events.add("flag.asked", item=f"flag/{i}", at=now - 600 + i)
    return p


def _states(ix) -> dict:
    return {i.id: i.state for i in ix.items("flag", moves=False)}


def _holding(ix, inside=None):
    """A thread holding the index's lock (as a fold does), running ``inside`` under it; ``go`` lets it finish."""
    held, go = threading.Event(), threading.Event()

    def hold():
        with ix.lock:
            if inside:
                inside()
            held.set()
            go.wait(10)
            if inside:
                ix.db.execute("commit")
    t = threading.Thread(target=hold)
    t.start()
    held.wait(10)
    return t, go


def _answered(fn, within=2.0):
    got = []
    t = threading.Thread(target=lambda: got.append(fn()))
    t.start()
    t.join(within)
    assert not t.is_alive(), "it waited for the index's lock"
    return got[0]


def test_a_reader_never_waits_for_the_lock_and_sees_a_fold_whole_or_not_at_all(p):
    ix = itemindex.index_for(p.events, p.model.spec, False)
    before = _states(ix)
    assert set(before.values()) == {"asked"} and len(before) == 20
    k, s = ix.known("flag"), ix.nid("shipped")
    table = ix.rows("flag")

    def half_a_fold():                         # (a fold's transaction: every item moved, not yet committed)
        ix.db.execute("begin immediate")
        ix.db.execute(f"update {table} set state = ? where kind = ?", (s, k))
    t, go = _holding(ix, half_a_fold)
    try:
        assert _answered(lambda: _states(ix)) == before             # none of it, and no wait
        assert _answered(lambda: ix.count("flag", ["shipped"])) == 0
    finally:
        go.set()
        t.join(10)
    assert set(_states(ix).values()) == {"shipped"}                  # all of it once committed


def test_a_snapshot_s_reads_are_of_one_moment(p):
    ix = itemindex.index_for(p.events, p.model.spec, False)
    k, s = ix.known("flag"), ix.nid("shipped")
    table = ix.rows("flag")
    with ix.snapshot():
        first = ix.count("flag", ["asked"])

        def fold():
            with ix.lock:
                ix.db.execute("begin immediate")
                ix.db.execute(f"update {table} set state = ? where kind = ?", (s, k))
                ix.db.execute("commit")
        w = threading.Thread(target=fold)
        w.start()
        w.join(10)
        assert not w.is_alive()                                       # the writer never waits for a reader
        assert ix.count("flag", ["asked"]) == first == 20             # still the moment the snapshot began
    assert ix.count("flag", ["asked"]) == 0


def test_a_page_s_read_takes_what_is_folded_while_another_folds_and_anyone_else_waits(p):
    ix = itemindex.index_for(p.events, p.model.spec, False)
    p.events.add("flag.researching", item="flag/1", at=time.time())
    t, go = _holding(ix)
    try:
        def page():
            with itemindex.may_lag():
                return {i.id: i.state for i in its.project(p.events, p.model.spec, "flag")}["flag/1"]
        assert _answered(page) == "asked"                            # what was folded: the engine folds the rest
        engine = threading.Thread(target=lambda: itemindex.index_for(p.events, p.model.spec, False))
        engine.start()
        engine.join(0.5)
        assert engine.is_alive()                                      # the engine's own read: caught up first
    finally:
        go.set()
        t.join(10)
    engine.join(10)
    with itemindex.may_lag():                                         # no one else folding: caught up as ever
        assert {i.id: i.state for i in its.project(p.events, p.model.spec, "flag")}["flag/1"] == "researching"


def test_a_reader_opens_the_file_again_after_it_was_closed(p):
    ix = itemindex.index_for(p.events, p.model.spec, False)
    assert len(_states(ix)) == 20
    ix.close()
    p.events.add("flag.asked", item="flag/99", at=time.time())
    ix = itemindex.index_for(p.events, p.model.spec, False)
    assert len(_states(ix)) == 21


def _steps_of(ix, fn) -> int:
    """How many SQLite virtual-machine steps (in hundreds) ``fn`` costs on the index, on this thread's connection."""
    n = [0]
    with ix.snapshot():
        c = ix.db
        c.set_progress_handler(lambda: n.__setitem__(0, n[0] + 1) or 0, 100)
        try:
            fn()
        finally:
            c.set_progress_handler(None, 0)
    return n[0]


LINKED = MODEL + """
  ticket:
    query: key.startswith('ticket/')
    fields:
      state:
        values: [open, done]
    relations:
      blocks: flag
    events:
      other:
        when: true
        '...': data
"""


def test_what_names_an_item_is_read_by_the_links_index_not_every_projection_s_table(tmp_path):
    """``links_to`` (an item page's readers and neighbours) reads the links naming the item by their index on what they
    name, then those rows' ids by their numbers: its cost does not grow with the items of every projection (joined to
    ``items``, the UNION ALL of every projection's table, SQLite read every table whole: 10-110 ms a call, measured)."""
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(LINKED))
    p = Project(mdl.load(tmp_path))
    now = time.time()
    p.events.add("ticket.opened", item="ticket/1", at=now - 10, data={"blocks": ["flag/1"]})

    def cost(n_more: int, tag: str) -> int:
        for i in range(n_more):
            p.events.add("flag.asked", item=f"flag/{tag}{i}", at=now - 5)
        ix = itemindex.index_for(p.events, p.model.spec, False)
        got = ix.links_to(["flag/1"])
        assert [(a, d) for a, _, d in got] == [("ticket/1", "flag/1")], got
        return _steps_of(ix, lambda: ix.links_to(["flag/1"]))
    few = cost(10, "a")
    many = cost(2000, "b")
    assert many <= few * 2 + 50, (few, many)


def test_a_short_whole_id_is_found_by_the_filters_never_by_reading_every_segment(tmp_path, monkeypatch):
    """An id shorter than ergostat's own (another system's, given with its events) is looked up whole first, by the
    head's index and the segments' filters, as a long one is: each such ``get`` read every sealed segment's ids
    (a run's start, looked up for each lease's end as the index folds it)."""
    from pathlib import Path

    from ergostat.segments import Segments
    sg = Segments(tmp_path / "seg", seal=50)
    for i in range(420):
        sg.add_many([{"id": f"ev-{i:05d}", "type": "x.made", "item": f"x/{i}", "at": 1000.0 + i}], new=True)
    read = []
    real = Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: (read.append(self.name) if self.suffix == ".ids"
                                                                   else None) or real(self, *a, **k))
    assert sg.get("ev-00007")["item"] == "x/7" and sg.get("ev-00415")["item"] == "x/415"
    assert len(read) <= 2                                             # the one segment it is in, at most
    assert sg.get("ev-0001")["id"].startswith("ev-0001")              # a prefix still finds the newest it begins


def test_a_page_s_reads_follow_the_record_files_at_most_every_moment(tmp_path, monkeypatch):
    """Within ``may_lag`` (a page's GET), the record's files are followed again only when last followed over
    ``SYNC_FRESH`` ago: a request asks the record's version and window dozens of times, each following the files under
    the record's lock while the engine writes. Anyone else follows them on every read, as before."""
    import os

    from ergostat import segments
    from ergostat.segments import Segments
    sg = Segments(tmp_path / "seg", seal=50)
    sg.add("x.made", item="x/1", at=1000.0)
    stats = []
    real = os.stat
    monkeypatch.setattr(segments.os, "stat", lambda *a, **k: stats.append(a[0]) or real(*a, **k))
    for _ in range(20):
        sg.last_seq()
    every = len(stats)
    assert every >= 20
    stats.clear()
    with itemindex.may_lag():
        for _ in range(20):                                           # (followed just now, outside: none again)
            sg.last_seq()
    assert len(stats) <= 4, len(stats)
    other = Segments(tmp_path / "seg", seal=50)                       # another process's write is seen after the moment
    other.add("x.made", item="x/2", at=1001.0)
    time.sleep(segments.SYNC_FRESH + 0.05)
    with itemindex.may_lag():
        assert sg.last_seq() == other.last_seq()
