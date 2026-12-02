"""``ergostat reset --yes`` forgets everything in the project's state folder but the keep-list (cli/record.py, KEEP):
the record and every part of ergostat's state worked out from it (the events query cache, modelling2's infer.db, ...),
so the next run starts clean and no stale event comes back."""

import os
import random
import signal
import subprocess
import sys
import textwrap
import time

import pytest

from ergostat import model as mdl
from ergostat.cli import main
from ergostat.cli.record import KEEP
from ergostat.store import Project

MODEL = """\
name: rs
uses:
  modelling:
    use: modelling2
    with: {accept: all, every: 2s}
stocks:
  queue:
    unit: items
    sensor:
      run: echo 3
      every: 1s
"""


def project(repo):
    (repo / "ergostat.yaml").write_text(textwrap.dedent(MODEL))
    m = mdl.load(repo)
    assert not [x for x in m.problems if x.level == "error"], [str(x) for x in m.problems if x.level == "error"]
    return Project(m)


def orders(p, n=40):
    t, rng = time.time() - 3600, random.Random(3)
    for i in range(n):
        for k, s in enumerate(["created", "paid", "shipped"]):
            p.events.add(f"order.{s}", source="shop", at=t + i * 30 + k * 7 + rng.random(),
                         data={"order_id": f"ord-{1000 + i}", "customer": f"cust-{i % 7}", "status": s})


def wait_for(cond, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.2)
    return cond()


@pytest.mark.slow
def test_reset_leaves_only_the_keep_list_and_the_next_run_starts_clean(tmp_path, capsys):
    repo = tmp_path / "repo"
    repo.mkdir()
    p = project(repo)
    d = p.dir
    orders(p)
    from ergostat import eventquery
    assert eventquery.run(p.events, {"query": "type == 'order.paid'"})["total"] == 40
    from ergostat.intake import token
    from ergostat.remote import instance
    tok = token.token(d)
    inst = instance.own(d)
    eng = subprocess.Popen([sys.executable, "-m", "ergostat", "-C", str(repo), "run", "--foreground", "--no-web"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        assert wait_for(lambda: (d / "modelling2" / "infer.db").exists() and (d / "heartbeat.json").exists(), 90), \
            sorted(os.listdir(d))
    finally:
        eng.send_signal(signal.SIGTERM)
        eng.wait(30)
    (d / "library" / "some-block").mkdir(parents=True, exist_ok=True)        # a block program's own state
    (d / "library" / "some-block" / "cursor.json").write_text("{}")
    (d / "new-part-of-ergostat.json").write_text("{}")                      # a file no list names: forgotten too
    before = set(os.listdir(d))
    assert {"eventquery.db", "modelling2", "events", "items"} <= before, sorted(before)
    capsys.readouterr()

    assert main(["-C", str(repo), "reset"]) == 0                             # without --yes: says, deletes nothing
    said = capsys.readouterr().out
    assert set(os.listdir(d)) == before
    assert "eventquery.db" in said and "modelling2/" in said and "it keeps:" in said and "repo.json:" in said

    assert main(["-C", str(repo), "reset", "--yes"]) == 0
    said = capsys.readouterr().out
    left = set(os.listdir(d))
    assert left <= set(KEEP), sorted(left - set(KEEP))
    assert {"repo.json", "intake.token"} <= left and "kept:" in said and "intake.token:" in said
    assert token.token(d) == tok                                             # collectors keep their token
    assert instance.own(d) == inst

    q = Project(mdl.load(repo))                                              # the next run: from nothing
    assert q.events.count() == 0
    assert eventquery.run(q.events, {"query": "type == 'order.paid'"})["total"] == 0
    from ergostat.numbers.projinfer import store as st
    with st.opened(q) as c:
        assert not st.meta(c, "cursor") and not st.meta(c, "candidates", {})


def test_reset_is_refused_while_a_kept_run_is_going(tmp_path, capsys):
    repo = tmp_path / "repo"
    repo.mkdir()
    p = project(repo)
    run = p.dir / "runs" / ("a" * 32)
    run.mkdir(parents=True)
    (run / "run.json").write_text("{}")
    (run / "pgid").write_text(str(os.getpgid(0)))                           # (this test's own group: alive)
    assert main(["-C", str(repo), "reset", "--yes"]) == 2
    assert "run --stop --runs" in capsys.readouterr().err and run.exists()
    (run / "exit").write_text('{"code": 0}')                                 # ended: no longer in the way
    assert main(["-C", str(repo), "reset", "--yes"]) == 0
    assert not (p.dir / "runs").exists()
