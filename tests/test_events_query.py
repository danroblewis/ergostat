"""The Events dashboard's query (SPEC §5a, *The Events dashboard's query*): plain words a full-text search, an
expression a filter, the scope words kept, an events panel's ``query:``, and ``unexplained()``: the events no
materialization takes, from the tally's postings, dropped once a materialization takes them, never by a scan."""

from __future__ import annotations

import textwrap
import time
from pathlib import Path

from ergostat import eventquery as eq
from ergostat import model as mdl
from ergostat.numbers import unexplained as ux
from ergostat.store import Project
from ergostat.web.server import Live, api

MODEL = """\
name: t
materializations:
  alert:
    query: key.startswith('alert/')
    fields:
      state:
        values: [new, closed]
    events:
      alert-fired:
        when: type == 'alert.fired'
        '...': data
        state: set('new')
      other:
        when: true
        '...': data
uses:
  modelling:
    use: modelling
    with:
      ai: false
      ignore-events: ['debug.*']
"""

FEED = """\
  feed:
    query: source == 'ec2-feed'
    key: [instance]
    fields:
      instance: text
      state: text
    events:
      changed:
        when: true
        instance: data.detail.instance
        state: data.detail.state
"""


def project(tmp_path: Path, text: str = MODEL) -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(text))
    m = mdl.load(tmp_path)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def again(p: Project) -> Project:
    return Project(mdl.load(Path(p.model.path).parent))


def emit(p: Project, n: int = 4) -> None:
    t = time.time() - 60
    for i in range(n):
        p.events.add("aws.eventbridge", source="ec2-feed", at=t + i,
                     data={"source": "aws.ec2", "detail": {"instance": f"i-{i}", "state": "running" if i % 2 else "stopped"}})
    p.events.add("alert.fired", item="alert/1", source="pager", data={"title": "disk full"}, at=t)   # taken by alert
    p.events.add("debug.tick", source="ec2-feed", data={}, at=t)                                    # ignored by the owner
    p.events.add("agent.ran", item="agent/x", source="ergostat", data={}, at=t)                     # ergostat's own


def events(p, **q):
    return api(Live(p), "events", {k: [str(v)] for k, v in q.items()})


def test_plain_words_are_a_full_text_search_and_an_expression_filters(tmp_path):
    assert eq.as_query("aws") == "has('aws')"
    assert eq.as_query("aws running") == "has('aws running')"                  # plain words: one phrase (the owner's)
    assert eq.as_query('aws  "running"') == "has('aws') and has('running')"     # phrases beside them: each of its own
    assert eq.as_query("source == 'x'") == "source == 'x'"
    assert eq.as_query("unexplained()") == "unexplained()"
    p = project(tmp_path)
    emit(p)
    got = events(p, query="aws")
    assert [e["type"] for e in got["events"]] == ["aws.eventbridge"] * 4 and got["total"] == 4
    assert not got["scanned"]                                            # from the trigram index
    assert events(p, query="aws running")["total"] == 0                     # not the words together anywhere
    got = events(p, query='aws "running"')
    assert {e["data"]["detail"]["state"] for e in got["events"]} == {"running"} and got["total"] == 2
    got = events(p, query="source == 'ec2-feed' and data.detail.state == 'running'")
    assert [e["data"]["detail"]["instance"] for e in got["events"]] == ["i-1", "i-3"]   # oldest first, as the record
    assert got["exact"]
    got = events(p, query="disk", item="alert/1")                        # the scope words still apply
    assert [e["item"] for e in got["events"]] == ["alert/1"]
    assert events(p, query="disk", item="alert/2")["events"] == []
    assert events(p, query="aws", n=1)["events"][0]["data"]["detail"]["instance"] == "i-3"   # the newest n


def test_a_quoted_phrase_is_the_phrase_and_a_hyphened_name_is_an_error_not_a_subtraction(tmp_path):
    """A user-sim finding: the words ``RDS DB Instance Event`` matched events with each word somewhere; in double quotes
    they are the phrase. ``data.detail-type == '…'`` (EventBridge's own field) matched 0 in silence, read as
    data.detail minus type: an error saying to write data['detail-type']."""
    assert eq.as_query('"RDS DB Instance Event"') == "has('RDS DB Instance Event')"
    assert eq.as_query('aws "disk full"') == "has('aws') and has('disk full')"
    assert eq.as_query('a b "c" d') == "has('a b') and has('c') and has('d')"
    assert eq.as_query('data.x == "a b"') == 'data.x == "a b"'
    p = project(tmp_path)
    emit(p)
    p.events.add("aws.eventbridge", source="rds-feed", data={"detail-type": "RDS DB Instance Event"})
    p.events.add("aws.eventbridge", source="rds-feed", data={"detail-type": "AWS API Call via CloudTrail",
                                                             "detail": {"eventSource": "rds DB", "x": "Instance Event"}})
    assert events(p, query="RDS DB Instance Event")["total"] == 1          # the words as one phrase
    assert events(p, query='"RDS DB" "Instance Event"')["total"] == 2      # two phrases, each anywhere
    assert events(p, query='"RDS DB Instance Event"')["total"] == 1
    import pytest
    with pytest.raises(eq.QueryError, match=r"data\['detail-type'\]"):
        events(p, query="source == 'rds-feed' and data.detail-type == 'RDS DB Instance Event'")
    assert events(p, query="data['detail-type'] == 'RDS DB Instance Event'")["total"] == 1
    assert events(p, query="time - 1 > 0")["total"] >= 1                     # a subtraction: spaced


def test_an_event_a_materialization_reads_by_its_own_time_carries_that_time(tmp_path):
    """The Events page's time is the recorded one (a backfill all at the moment it arrived); where a materialization reads an
    event by its own time (``time: data.time``), the event carries that time too (``own``), for its own column."""
    p = project(tmp_path, MODEL.replace("materializations:\n", "materializations:\n" + FEED.replace(
        "    key: [instance]\n", "    key: [instance]\n    time: data.time\n"), 1))
    t = time.time()
    p.events.add("aws.eventbridge", source="ec2-feed", at=t,
                 data={"time": "2026-11-30T11:45:42Z", "detail": {"instance": "i-9", "state": "running"}})
    p.events.add("alert.fired", item="alert/1", data={"title": "x"}, at=t)
    for got in (events(p), events(p, query="has('i-9') or has('x')")["events"]):     # the plain list, a query's
        by = {e["type"]: e for e in got}
        assert by["aws.eventbridge"]["own"] == 1796039142.0 and by["aws.eventbridge"]["time"] == t
        assert "own" not in by["alert.fired"]


def test_runs_are_left_out_unless_asked_and_a_bad_query_is_said(tmp_path):
    p = project(tmp_path)
    emit(p)
    assert events(p, query="has('agent')")["events"] == []
    assert [e["type"] for e in events(p, query="has('agent')", runs=1)["events"]] == ["agent.ran"]
    import pytest
    with pytest.raises(eq.QueryError):
        events(p, query="data.(")


def test_a_log_keeps_an_event_query(tmp_path):
    text = MODEL + textwrap.dedent("""\
        dashboards:
          feed:
            panels:
              - {panel: log, query: {events: "source == 'ec2-feed' and unexplained()"}}
          bad:
            panels:
              - {panel: log, query: {events: "data.("}}
        """)
    (tmp_path / "ergostat.yaml").write_text(text)
    from ergostat import spec
    _, problems = spec.read(tmp_path / "ergostat.yaml", extremes=False)
    errs = [str(x) for x in problems if x.level == "error"]
    assert len(errs) == 1 and "bad.panels[0].query" in errs[0] and "does not parse" in errs[0], errs


def test_unexplained_lists_what_no_materialization_takes_and_drops_it_once_one_does(tmp_path):
    p = project(tmp_path)
    emit(p)
    got = events(p, query="unexplained()")
    assert got["events"] == [] and got["unexplained"].startswith("not counted")       # nothing indexed it yet: not 0
    ux.update(p)                                                          # the tally (the events loop's sensor)
    got = events(p, query="unexplained()")
    assert [e["type"] for e in got["events"]] == ["aws.eventbridge"] * 4 and "unexplained" not in got
    assert got["total"] == 4 and got["rechecked"] == 5 and got["dropped"] == 1    # debug.tick: the owner ignores it
    assert [e["data"]["detail"]["instance"] for e in events(p, query="unexplained() and has('running')")["events"]] == ["i-1", "i-3"]
    # a materialization that takes them now: they drop out, and their postings with them
    p.model.path.write_text(p.model.path.read_text().replace("materializations:\n", "materializations:\n" + FEED, 1))
    p = again(p)
    got = events(p, query="unexplained()")
    assert got["events"] == [] and got["dropped"] == 5 and got["total"] == 0
    (left,) = eq.index_for(p.events).unexplained()                        # the taken ones' postings gone, the ignored kept
    assert eq.index_for(p.events).events_of([left])[0]["type"] == "debug.tick"


def test_unexplained_reads_only_its_candidates(tmp_path):
    p = project(tmp_path)
    t = time.time() - 3600
    for i in range(3000):                                                 # taken by alert: never candidates
        p.events.add("alert.fired", item=f"alert/{i}", source="pager", data={"title": "x"}, at=t + i * 0.1)
    p.events.add("odd.thing", source="elsewhere", data={"why": "nobody"}, at=t + 400)
    ux.update(p)
    read = []
    real = eq.Index.events_of

    def counted(self, seqs):
        read.append(len(seqs))
        return real(self, seqs)
    eq.Index.events_of = counted
    try:
        got = events(p, query="unexplained()")
    finally:
        eq.Index.events_of = real
    assert [e["type"] for e in got["events"]] == ["odd.thing"]
    assert sum(read) == 1 and got["walked"] == 1                          # the one candidate, no other event read


def test_the_tally_indexes_only_the_new_events(tmp_path):
    p = project(tmp_path)
    emit(p)
    ux.update(p)
    ix = eq.index_for(p.events)
    assert len(ix.unexplained()) == 5 and ix.unexplained_indexed() == p.events.last_seq()
    emit(p, 2)
    ux.update(p)
    assert len(ix.unexplained()) == 8


def test_two_processes_indexing_one_file_never_clash_on_a_new_path(tmp_path):
    """The engine, the page's server and a sensor's program each open the index: a path one adds is the other's too (no
    UNIQUE paths.path error), a query in the other finds events under it, and no event is indexed twice."""
    p = project(tmp_path)
    a, b = eq.Index(p.events), eq.Index(p.events)                       # two processes' handles on one file
    p.events.add("aws.eventbridge", source="ec2-feed", data={"detail": {"brand_new_path": "x"}})
    assert a.catch_up() == 1
    p.events.add("aws.eventbridge", source="ec2-feed", data={"detail": {"brand_new_path": "y"}})
    assert b.catch_up() == 1                                           # b never saw a's new path: no IntegrityError
    assert len(b.lookup("data.detail.brand_new_path", "x")) == 1        # a's path, found by b
    assert a.catch_up() == 0                                           # nothing indexed twice
    n = a.db.execute("select count(*) from post p join paths x on x.id = p.p where x.path = 'data.detail.brand_new_path'")
    assert n.fetchone()[0] == 2
    a.close(), b.close()


def test_the_open_indexes_never_keep_a_gone_projects_record_alive(tmp_path):
    """The process's open indexes (the events query's and the item index's) hold the record they follow weakly: a
    project gone (a page served and closed, a test's fixture torn down) frees its record and all it has read, and its
    query index is closed the next time one is asked for, so a process that opens many never piles them up."""
    import gc
    import weakref

    from ergostat.spec import itemindex
    for d in ("a", "b"):
        (tmp_path / d).mkdir()
    p = project(tmp_path / "a")
    emit(p)
    eq.index_for(p.events)
    itemindex.index_for(p.events, p.model.spec, False)
    gone, key = weakref.ref(p.events), str(eq.state_dir(p.events))
    del p
    gc.collect()
    assert gone() is None
    q = project(tmp_path / "b")
    eq.index_for(q.events)
    assert key not in eq._OPEN


def test_a_long_record_is_never_indexed_whole_under_the_lock_and_fills_back_in_the_background(tmp_path, monkeypatch):
    """The first ask of a long record indexes its newest STEP_MOST events and answers, saying it is still indexing and
    from when; the rest is filled back a chunk at a time by a thread that lets the lock go between chunks, and then the
    answers are the whole record's. A record of transcripts made the first ask a minutes-long build under the
    process-wide lock, every events answer waiting behind it."""
    import threading
    monkeypatch.setattr(eq, "STEP_MOST", 300)
    monkeypatch.setattr(eq, "CHUNK", 100)
    p = project(tmp_path)
    t = time.time() - 3600
    p.events.add_many([{"type": "tick", "source": "ec2-feed", "at": t + i, "data": {"n": i, "odd": i % 2}}
                       for i in range(1000)], new=True)
    filled = []
    monkeypatch.setattr(eq, "fill", filled.append)
    got = eq.run(p.events, {"query": "data.odd == 1", "limit": 500})
    ix = eq.index_for(p.events)
    assert ix.count() == 300 and ix in filled and got["indexing"] and got["indexed_since"] == t + 700
    assert got["total"] == 150                                         # the newest 300 alone, said as such
    monkeypatch.setattr(eq, "fill", FILL)
    held = []
    real = eq.Index._index
    monkeypatch.setattr(eq.Index, "_index", lambda self, *a, **k: held.append(eq._LOCK._is_owned()) or real(self, *a, **k))
    eq.fill(ix)
    for th in [x for x in threading.enumerate() if x.name == "eventquery-fill"]:
        th.join(10)
    assert ix.count() == 1000 and all(held) and len(held) >= 7          # a chunk a time, each under the lock
    got = eq.run(p.events, {"query": "data.odd == 1", "limit": 500})
    assert got["total"] == 500 and "indexing" not in got


FILL = eq.fill
