"""Read-your-writes for item reads (B3) and the thin read client (B8): ``ergostat item --after X`` and the socket's
``item`` / ``items`` with ``after`` wait (bounded) until the record holds event X; a run is given ``ERGOSTAT_SEQ`` (its
reads include every event recorded before it) and ``ERGOSTAT_READ`` (``python -m ergostat.calls.client``), which reads
items from the engine in milliseconds and falls back to ``ergostat item`` with none listening."""

import json
import os
import shlex
import subprocess
import sys
import textwrap
import threading
import time
import urllib.error
import urllib.request

import pytest

from ergostat import model as mdl
from ergostat.calls import client
from ergostat.cli import main
from ergostat.spec import readafter
from ergostat.spec.engine import Engine
from ergostat.store import Project

PY = shlex.quote(sys.executable)

MODEL = """
name: readafter
materializations:
  job:
    query: key.startswith('job/')
    fields:
      state:
        values: [ready, done]
    events:
      job-arrived:
        when: type == 'job.arrived'
        '...': data
        state: set('ready')
      job-done:
        when: type == 'job.done'
        '...': data
        state: set('done')
      other:
        when: true
        '...': data
"""

PROBE = """
import json, os, shlex, subprocess, sys
item = os.environ["ERGOSTAT_ITEM"]
r = subprocess.run(shlex.split(os.environ["ERGOSTAT_READ"]) + ["item", item], capture_output=True, text=True)
out = {k: os.environ.get(k) for k in ("ERGOSTAT_SEQ", "ERGOSTAT_READ")}
out["read"] = {"code": r.returncode, "out": r.stdout, "err": r.stderr}
with open("probe.json.tmp", "w") as f:
    json.dump(out, f)
os.replace("probe.json.tmp", "probe.json")
print(json.dumps({"event": "job.done"}))
"""


def project(tmp_path, blocks: str = "") -> Project:
    (tmp_path / "ergostat.yaml").write_text(textwrap.dedent(MODEL) + blocks)
    return Project(mdl.load(tmp_path))


def later(fn, seconds: float) -> threading.Thread:
    t = threading.Thread(target=lambda: (time.sleep(seconds), fn()), daemon=True)
    t.start()
    return t


def test_wait_returns_at_once_for_a_recorded_event_and_waits_for_one_to_come(tmp_path):
    p = project(tmp_path)
    ev = p.events.add("job.arrived", item="job/1", source="test")
    assert readafter.wait(p.events, ev["id"]) == ev["seq"]
    assert readafter.wait(p.events, str(ev["seq"])) == ev["seq"]
    assert readafter.wait(p.events, None) is None and readafter.wait(p.events, "") is None
    with pytest.raises(readafter.NotYet):
        readafter.wait(p.events, "not-an-event", timeout=0.2)
    with pytest.raises(readafter.NotYet):
        readafter.wait(p.events, str(ev["seq"] + 5), timeout=0.2)
    later(lambda: p.events.add("job.arrived", item="job/2", source="test", id="late-one"), 0.3)
    t = time.monotonic()
    assert readafter.wait(p.events, "late-one", timeout=5) > ev["seq"]
    assert time.monotonic() - t < 4


def test_the_command_waits_for_after_and_says_so_past_the_wait(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("ERGOSTAT_NO_SOCKET", "1")
    p = project(tmp_path)
    later(lambda: p.events.add("job.arrived", item="job/7", source="test", id="seven", data={"n": 7}), 0.3)
    assert main(["-C", str(tmp_path), "item", "--materialization", "job", "--after", "seven", "--json"]) == 0
    assert [i["id"] for i in json.loads(capsys.readouterr().out)["items"]] == ["job/7"]
    assert main(["-C", str(tmp_path), "item", "job/7", "--after", "seven", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["fields"]["n"] == 7
    assert main(["-C", str(tmp_path), "item", "--after", "never", "--wait", "0.2", "--json"]) == 3
    assert "not recorded yet" in capsys.readouterr().err
    assert main(["-C", str(tmp_path), "item", "--after", "seven", "--at", "1h"]) == 2


def test_the_socket_and_the_thin_client_read_after_an_event(tmp_path):
    p = project(tmp_path)
    p.events.add("job.arrived", item="job/1", source="test", data={"n": 1})
    e = Engine(p, say=lambda s: None)
    e.start_all()
    try:
        later(lambda: p.events.add("job.arrived", item="job/2", source="test", id="second", data={"n": 2}), 0.3)
        got = client.items("job", after="second", path=e.socket)
        assert sorted(i["id"] for i in got["items"]) == ["job/1", "job/2"] and got["total"] == 2
        assert client.item("job/2", path=e.socket)["fields"]["n"] == 2
        assert client.item("job/9", path=e.socket) is None
        assert [i["id"] for i in client.every("job", state="ready", path=e.socket)] in (["job/2", "job/1"], ["job/1", "job/2"])
        with pytest.raises(client.Refused) as no:
            client.items("job", after="never", wait=0.2, path=e.socket)
        assert no.value.code == 3
        env = {**os.environ, "ERGOSTAT_SOCKET": e.socket}
        r = subprocess.run([sys.executable, "-m", "ergostat.calls.client", "items", "--materialization", "job", "--all",
                            "--after", "second"], capture_output=True, text=True, env=env, cwd=tmp_path)
        assert r.returncode == 0, r.stderr
        assert sorted(i["id"] for i in json.loads(r.stdout)) == ["job/1", "job/2"]
        r = subprocess.run([sys.executable, "-m", "ergostat", "-C", str(tmp_path), "item", "--materialization", "job", "--json",
                            "--after", "second"], capture_output=True, text=True, env=env)
        assert r.returncode == 0, r.stderr
        assert json.loads(r.stdout)["total"] == 2
    finally:
        e.close()
    r = subprocess.run([sys.executable, "-m", "ergostat.calls.client", "item", "job/2"], capture_output=True, text=True,
                       env={**os.environ, "ERGOSTAT_NO_SOCKET": "1"}, cwd=tmp_path)      # no engine: the command's answer
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["fields"]["n"] == 2


def test_a_run_is_given_its_start_seq_and_the_read_command(tmp_path):
    (tmp_path / "probe.py").write_text(PROBE)
    p = project(tmp_path, textwrap.dedent(f"""
        blocks:
          probe:
            type: program
            run: {json.dumps(f"{PY} probe.py")}
            takes: {{materialization: job, at: ready, to: [done]}}
        """))
    e = Engine(p, say=lambda s: None)
    e.start_all()
    try:
        ev = p.events.add("job.arrived", item="job/1", source="test", data={"n": 1})
        end = time.time() + 20
        while time.time() < end and not (tmp_path / "probe.json").exists():
            time.sleep(0.05)
        got = json.loads((tmp_path / "probe.json").read_text())
    finally:
        e.close()
    assert int(got["ERGOSTAT_SEQ"]) >= ev["seq"]
    assert got["ERGOSTAT_READ"].endswith("-m ergostat.calls.client")
    assert got["read"]["code"] == 0, got["read"]["err"]
    assert json.loads(got["read"]["out"])["fields"]["n"] == 1


def test_the_item_api_reads_after_an_event(tmp_path):
    from http.server import ThreadingHTTPServer

    from ergostat.web.server import handler
    p = project(tmp_path)
    p.events.add("job.arrived", item="job/1", source="test")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler(p))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/api/items"

    def get(q):
        try:
            with urllib.request.urlopen(url + q, timeout=20) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    try:
        assert get("?materialization=job")[0] == 200                       # (a snapshot made, then kept a moment)
        ev = p.events.add("job.arrived", item="job/2", source="test", data={"n": 2})
        code, got = get(f"?materialization=job&after={ev['id']}")
        assert code == 200 and "job/2" in [i["id"] for i in got["items"]]
        code, got = get(f"/job%2F2?after={ev['seq']}")
        assert code == 200 and got["fields"]["n"] == 2
        assert get("?after=never&wait=0.2")[0] == 400
        assert get(f"?after={ev['id']}&at=1700000000")[0] == 400
    finally:
        srv.shutdown()
