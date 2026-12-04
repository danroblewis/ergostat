import os, sys, tempfile, time
from pathlib import Path
from tests.conftest import vm_server, VM_ENV
QS = [l for l in open(sys.argv[1]).read().splitlines() if l.strip()]
with vm_server(Path(tempfile.mkdtemp())) as url:
    os.environ[VM_ENV] = os.environ["ERGOSTAT_METRICS_URL"] = url
    os.environ.setdefault("ERGOSTAT_HOME", tempfile.mkdtemp())
    from tests.model_algebra import worlds
    from tests.model_algebra.adapter import outcome, run
    w = worlds.story1_world(Path(tempfile.mkdtemp()))
    from ergostat import eventquery
    ix = eventquery.index_for(w.p.events); ix.catch_up()
    win = ix.window(w.since, w.until); print("window events", len(win) if win is not None else None, "all", ix.count(), "unexplained", len(ix.unexplained()), "unexpl in win", len(ix.unexplained() & win) if win is not None else None)
    for q in QS:
        t = time.monotonic()
        for k in range(2 if q.startswith("T ") else 1):
            o = outcome(q[2:] if q.startswith("T ") else q, w, written=True)
        print(round((time.monotonic()-t)*1000/ (2 if q.startswith("T ") else 1)), "ms", q, "->", {k: v for k, v in o.items() if k != "columns"})
