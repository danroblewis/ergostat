"""Serve the "Story 1 at 15 minutes" fixture (tests/fixtures/story1) for screenshots and design reviews: its record
seeded at the moment the mockups show, the page served alone (no block runs, no AI is called).

    uv run python scripts/story1_serve.py [--port 8931] [--dir PATH] [--held]

--held adds Story 3's goal stuck on a failing AI block, its runs' logs and transcripts, and a decision about it.

It serves on --port exactly (it stops, saying so, when that port is taken: never on another one), prints the page's
address and stays up until stopped."""

import argparse
import importlib.util
import socket
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ergostat import web  # noqa: E402

spec = importlib.util.spec_from_file_location("story1_build", ROOT / "tests" / "fixtures" / "story1" / "build.py")
story1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(story1)

ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("--port", type=int, default=8931)
ap.add_argument("--held", action="store_true", help="add Story 3's goal stuck on a failing block (build(held=True))")
ap.add_argument("--pages", action="store_true", help="modelling's pages: ask (a question answered with a page)")
ap.add_argument("--assist", action="store_true", help="a person role helped by an AI candidate (moving: phase: assist)")
ap.add_argument("--dir", type=Path, help="where to build the project (emptied first; default a new temporary one)")
a = ap.parse_args()
with socket.socket() as s:                    # the port asked for, or none: another one would be someone else's page
    try:
        s.bind(("127.0.0.1", a.port))
    except OSError:
        sys.exit(f"story1: port {a.port} is in use (another server there?): give a free one with --port")
d = a.dir or Path(tempfile.mkdtemp(prefix="story1-")) / "chirp"
t = time.time()
p = story1.build(d, t, held=a.held, pages=a.pages, assist=a.assist)
print(f"story1: {p.events.count() if hasattr(p.events, 'count') else ''} events in {d} ({time.time() - t:.1f} s)", flush=True)
server, url = web.serve(p, a.port)
if server.server_address[1] != a.port:        # (taken between the check and the bind)
    server.server_close()
    sys.exit(f"story1: port {a.port} was taken meanwhile: give a free one with --port")
print(url, flush=True)
try:
    while True:
        time.sleep(3600)
except KeyboardInterrupt:
    pass
