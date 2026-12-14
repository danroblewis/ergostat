"""Ergostat's own temporary folders, in the system's temporary folder: each is removed by what made it when it is done
with it (a judge's trial, a drafted program, a materialization's draft, a parity session's empty folder, a claim's checkout)
or, for what is kept on purpose for a while (``try_use``'s scratch copy, which ``coherence`` reads afterwards), by
``sweep``: at an engine's start and an MCP server's, every one of these older than a day is removed, so one left by a
process killed before its cleanup does not stay."""

from __future__ import annotations

import os
import shutil
import tempfile
import threading
import time
from pathlib import Path

PREFIXES = ("ergostat-judge-", "ergostat-try-", "ergostat-draft-", "ergostat-drafted-", "ergostat-parity-",
            "ergostat-claim-", "ergostat-bench-")
OLD = 86400.0           # seconds: a folder of these not changed for this long is left over


def _newest(d: Path) -> float:
    """When ``d`` or anything directly in it last changed (a scratch copy's record grows a level down: its home)."""
    t = d.lstat().st_mtime
    try:
        for x in os.scandir(d):
            try:
                t = max(t, x.stat(follow_symlinks=False).st_mtime)
            except OSError:
                pass
    except OSError:
        pass
    return t


def sweep(older: float = OLD, root: str | Path | None = None, now: float | None = None,
          prefixes: tuple[str, ...] = PREFIXES) -> list[str]:
    """Each of ergostat's temporary folders (``prefixes``) in ``root`` (the system's temporary folder) of this user,
    unchanged for ``older`` seconds, removed: the names removed. Never a link, never another user's."""
    root = Path(root or tempfile.gettempdir())
    now = time.time() if now is None else now
    gone = []
    try:
        entries = list(os.scandir(root))
    except OSError:
        return gone
    uid = os.getuid()
    for x in entries:
        if not x.name.startswith(prefixes):
            continue
        try:
            st = x.stat(follow_symlinks=False)
            if x.is_symlink() or not x.is_dir(follow_symlinks=False) or st.st_uid != uid:
                continue
            if now - _newest(Path(x.path)) < older:
                continue
        except OSError:
            continue
        shutil.rmtree(x.path, ignore_errors=True)
        if not os.path.lexists(x.path):
            gone.append(x.name)
    return gone


def sweep_soon() -> None:
    """``sweep`` on a thread of its own, so a start never waits for it."""
    threading.Thread(target=lambda: sweep(), name="ergostat-tempdirs-sweep", daemon=True).start()
