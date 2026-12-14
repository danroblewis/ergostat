"""storage: in the YAML (SPEC §4b), and the page's answers bounded: none grows with the record, and a
client that went away is a quiet line, not a traceback."""

from __future__ import annotations

import json
import socket
import time
import urllib.request

import pytest

from ergostat.storage import Storage, parse
from tests.ports import free_port


def test_storage_defaults_and_what_it_says():
    s = parse(None, [])
    assert s == Storage() and s.url is None and s.run is None and s.horizon("x") == 7 * 86400
    wrong: list[str] = []
    s = parse({"events": "sqlite", "measurements": {"url": "http://h:1", "run": "victoria-metrics"},
               "rollup": {"after": "2d", "materializations": {"session": "1h", "case": "never"}, "every": "10m"}}, wrong)
    assert not wrong
    assert (s.events, s.url, s.run) == ("sqlite", "http://h:1", "victoria-metrics")
    assert (s.horizon("session"), s.horizon("case"), s.horizon("other"), s.every) == (3600.0, None, 2 * 86400, 600.0)
    parse({"events": "kafka", "measurements": {"tiers": {"7m": "1d", "10m": "2d"}}, "rollup": {"after": "soon"}, "x": 1}, wrong)
    assert len(wrong) == 4 and any("no longer" in w for w in wrong) and any("kafka" in w for w in wrong)


def test_storage_in_the_yaml_chooses_the_backends(tmp_path):
    from ergostat import model as mdl
    from ergostat.store import Project
    (tmp_path / "ergostat.yaml").write_text("storage:\n  events: sqlite\n  measurements: {url: 'http://127.0.0.1:9'}\n")
    p = Project(mdl.load(tmp_path))
    assert p.events.name == "sqlite" and p.measurements.name == "victoriametrics" and p.measurements.base == "http://127.0.0.1:9"
    (tmp_path / "ergostat.yaml").write_text("storage:\n  events: segments\n")
    assert Project(mdl.load(tmp_path)).events.name == "segments"
    (tmp_path / "ergostat.yaml").write_text("storage:\n  events: nope\n")
    with pytest.raises(mdl.ModelError, match="storage.events: 'nope' is not a backend"):
        mdl.load(tmp_path)


def test_answers_are_bounded_however_long_the_record(project):
    from ergostat.web import serve
    project.events.add_many([{"type": "x.y", "item": f"t/{i}", "data": {"i": i}, "at": time.time() - 3600 + i * 0.1}
                             for i in range(3000)])
    server, url = serve(project, free_port())
    try:
        def get(path):
            with urllib.request.urlopen(url + path, timeout=20) as r:
                return json.loads(r.read())
        assert len(get("/api/events?n=100000")) == 1000
        older = get("/api/events?n=10")
        assert [e["seq"] for e in get(f"/api/events?n=5&before={older[0]['seq']}")] == [e["seq"] - 5 for e in older[:5]]
        items = get("/api/items")
        assert items["total"] == 3000 and len(items["items"]) == 500
        assert len(get("/api/items?offset=2900")["items"]) == 100
    finally:
        server.shutdown()
        server.server_close()


def test_a_client_that_went_away_is_one_quiet_line(project, capsys):
    from ergostat.web import serve
    server, url = serve(project, free_port())
    try:
        port = int(url.rsplit(":", 1)[1])
        for _ in range(5):                   # ask for the page, and hang up before it is written
            s = socket.create_connection(("127.0.0.1", port))
            s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")
            s.sendall(f"GET /api/graph HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode())
            s.close()
        with urllib.request.urlopen(url + "/api/status", timeout=20) as r:     # and it still answers
            assert r.status == 200
        time.sleep(0.5)
    finally:
        server.shutdown()
        server.server_close()
    err = capsys.readouterr().err
    assert "Traceback" not in err


def test_send_to_a_gone_client_logs_one_line(capsys):
    from ergostat.web.server import went_away
    went_away("/api/graph?view=x", 4096 * 1024, BrokenPipeError(32, "Broken pipe"))
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and "/api/graph was sent (4096 KB, BrokenPipeError)" in err and "Traceback" not in err


def test_one_snapshot_is_made_however_many_ask_at_once(project, monkeypatch):
    import threading

    from ergostat import state as st
    from ergostat.web.server import Live
    made = []
    real = st.snapshot

    def slow(*a, **k):
        made.append(1)
        time.sleep(0.3)
        return real(*a, **k)
    monkeypatch.setattr(st, "snapshot", slow)
    live = Live(project)
    got = []
    ts = [threading.Thread(target=lambda: got.append(live.snapshot(project, 3600.0, None))) for _ in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert len(made) == 1 and len(got) == 8 and all(g is got[0] for g in got)


def test_while_the_next_snapshot_is_made_the_others_answer_from_the_last(project, monkeypatch):
    """Past its 1.5 s, one request makes the next snapshot and the others asking meanwhile take the last one, never
    waiting for it: on a long run's record a snapshot took longer to make than it was kept, so a page's panels queued
    behind one making after another. One with none yet to take still waits for the one being made."""
    import threading

    from ergostat import state as st
    from ergostat.web import server as ws
    real, made, go = st.snapshot, [], threading.Event()

    def slow(*a, **k):
        made.append(1)
        if len(made) > 1:
            go.wait(10)
        return real(*a, **k)
    monkeypatch.setattr(st, "snapshot", slow)
    live = ws.Live(project)
    first = live.snapshot(project, 3600.0, None)
    monkeypatch.setattr(ws, "SNAP_FRESH", 0.0)              # (it is past its time at once)
    maker = threading.Thread(target=lambda: live.snapshot(project, 3600.0, None))
    maker.start()
    while len(made) < 2:
        time.sleep(0.01)
    t = time.monotonic()
    others = [live.snapshot(project, 3600.0, None) for _ in range(5)]
    assert time.monotonic() - t < 1.0 and all(o is first for o in others) and len(made) == 2
    go.set()
    maker.join()
    assert live.snapshot(project, 3600.0, None) is not first    # (none being made: this one makes its own)


def test_a_record_made_before_the_segmented_log_stays_on_sqlite(tmp_path):
    """Upgrading never hides a project's history: an existing events.db is read unless the YAML names a backend."""
    from ergostat.storage import Storage, events_backend, parse
    (tmp_path / "events.db").write_bytes(b"")
    assert events_backend(Storage(), tmp_path) == "sqlite"
    named = parse({"events": "segments"}, [])
    assert events_backend(named, tmp_path) == "segments"
    assert events_backend(Storage(), tmp_path / "fresh") == "segments"


def test_a_page_s_read_of_a_stale_snapshot_has_the_next_made_behind_it(project, monkeypatch):
    """A page's GET (``may_lag``) finding the snapshot past its 1.5 s answers from it at once and has the next made in
    a thread of its own: no panel pays for making it (1.2 to 2 s on a long run, measured). Asked elsewhere (a
    command, a test), the stale one is made again first, as before."""
    import threading

    from ergostat import state as st
    from ergostat.spec.itemindex import may_lag
    from ergostat.web import server as ws
    real, made, go = st.snapshot, [], threading.Event()

    def slow(*a, **k):
        made.append(threading.current_thread().name)
        if len(made) > 1:
            go.wait(10)
        return real(*a, **k)
    monkeypatch.setattr(st, "snapshot", slow)
    live = ws.Live(project)
    first = live.snapshot(project, 3600.0, None)
    monkeypatch.setattr(ws, "SNAP_FRESH", 0.0)
    t = time.monotonic()
    with may_lag():
        again = live.snapshot(project, 3600.0, None)
    assert again is first and time.monotonic() - t < 1.0
    while len(made) < 2:
        time.sleep(0.01)
    assert made[1] == "ergostat-snapshot"                          # made behind it, in a thread of its own
    go.set()
