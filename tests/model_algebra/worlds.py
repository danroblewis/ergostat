"""The worlds the corpus asks: Story 1's fixture (tests/fixtures/story1, held=True, as docs/QUERYING.md's own test
binds it) and generated models (gen_model). Each is built once a process, in a folder the caller names."""

from __future__ import annotations

import importlib.util
import time
from pathlib import Path

from . import gen_model
from .adapter import World

ROOT = Path(__file__).resolve().parents[2]
ENTRY = "ergostat.inbox/change/d4e8a7"      # the decision waiting about the stopper (story1 build.py, held=True)

_SPEC = importlib.util.spec_from_file_location("story1_build_algebra", ROOT / "tests" / "fixtures" / "story1" / "build.py")
story1 = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(story1)


def story1_world(dest: Path) -> World:
    from ergostat.web.server import Live
    now = time.time()
    p = story1.build(dest / "chirp", now, held=True)
    values = {"system": "chirp", "item": story1.worked_task(p), "session": story1.WORKED, "agent": "drafter",
              "goal": "tasks-running-held", "projection": "task"}
    return World("story1", p, Live(p), now, now - 900, now + 5, values)


def generated_world(seed: int, dest: Path) -> World | None:
    """The model drawn from ``seed`` with its record, or None when it does not load (redrawn by the caller)."""
    from ergostat import model as mdl
    from ergostat.store import Project
    from ergostat.web.server import Live
    d = gen_model.draw(seed)
    gen_model.write(d, dest)
    try:
        m = mdl.load(dest)
    except Exception:                                  # (a model that fails is redrawn, never tested: 8.2)
        return None
    p = Project(m)
    now = time.time()
    gen_model.record(p, d, now)
    return World(f"gen-{seed}", p, Live(p), now, now - 3 * 3600, now + 5, {"system": ""}, facts=d)
