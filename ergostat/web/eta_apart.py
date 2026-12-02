"""The forecast worked out in a process of its own (``eta_api._apart``): given on stdin ``{"repo", "dir", "kinds",
"whatif", "mark", "old"}`` (pickled), it loads the model from the repository and the record from its state directory, as the
page server does, works the forecast out (``eta_api._work``) and writes ``{"ans", "fp"}``, pickled, on stdout. The page server's process is never held by the simulation (seconds of pure Python)."""

from __future__ import annotations

import pickle
import sys
from pathlib import Path


def main() -> int:
    ask = pickle.loads(sys.stdin.buffer.read())
    from .. import model as mdl
    from ..numbers.closedloop import parse_whatif
    from ..store import Project
    from .eta_api import _work
    m = mdl.load(Path(ask["repo"]))
    spec = getattr(m, "spec", None)
    if spec is None:
        return 2
    p = Project(m, Path(ask["dir"]), note=False)
    w = parse_whatif(spec, ask.get("whatif") or {})[1]
    ans, fp = _work(p, spec, ask["kinds"], w, tuple(ask.get("mark") or (None,)), ask.get("old"))
    sys.stdout.buffer.write(pickle.dumps({"ans": ans, "fp": fp}))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
