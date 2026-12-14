"""The engine's own faults (SPEC §9.1, *The engine's own faults*): a part of its loop that raised (the joins, a
materialization's emit outbox, the triggers, the schedules, the messages' sweep, the workspaces, the actions, the
evaluation) or a step after a block's run (its costs, its claims, its workspace's release), recorded on change only:

- ``ergostat.fault.started`` when one begins, with its part, why, and since when;
- ``ergostat.fault.changed`` when its why changes while it lasts;
- ``ergostat.fault.cleared`` when the part next succeeds, with how long it lasted.

Each about its item, ``ergostat.fault/<part>``: one object per part of the loop, of the built-in materialization
``ergostat.fault`` (``kind``): open while it fails, cleared when it next succeeds, each time it failed in its history
(started, changed, cleared, with how long it lasted). A pass that fails the same way again records nothing. What is
open now is also kept in ``<state>/faults.json``, a cache written beside each of those events (never anything the
events do not say), read by the snapshot, where the page's faults show it beside the failing sensors, so the status
reads no index for it; the engine reads it back when it starts, so a fault open when it stopped is cleared on its
first good pass."""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

FAULT = "ergostat.fault"
STATE = "faults.json"
SOURCE = "ergostat"


STATES = ["open", "cleared"]


def kind():
    """``ergostat.fault``: one object per part of the engine's loop that faulted, open or cleared (SPEC §9.1)."""
    from .spec.ir import ItemKind
    from .spec.handlers import compile_value
    on = {f"{FAULT}.started": "open", f"{FAULT}.changed": "open", f"{FAULT}.cleared": "cleared"}
    k = ItemKind(FAULT, f"{FAULT}/*", list(STATES), on,
                 ["what", "why", "about", "asked", "waits", "do", "since", "lasted"], {}, None,
                 "each part of the engine's own loop that failed: open while it fails, cleared when it next "
                    "succeeds, with what, why, since when and how long it lasted; its history each time it failed. "
                    "Ergostat counts the open ones in the page's header (N engine faults, a link to them) and in the "
                    "overview's Health panel; none asks for an answer: it clears itself when its part next succeeds, "
                    "and one that stays open is a part of the engine's work not being done (built in, SPEC §9.1)",
                    sealed=True, finished=["cleared"])
    # its name is what failed, in words (its page's heading, a list's first column: story 6's G3), never its part's id
    k.display = compile_value("what", {}, ("what", "key"))
    return k


def do_of(part: str, about: dict | None) -> dict | None:
    """What the owner can do about a fault (story 6's G4), as a link pair with its words, set by the part that failed:
    accept: all's answer that gave up, answered in the Inbox (its entry); a block's step, the block's page (its runs);
    an emit for a materialization, the materialization's page; none when nothing can be done but wait (it clears itself when its
    part next succeeds)."""
    from urllib.parse import quote
    about = about or {}
    if part.startswith("accept-all/") and about.get("entry"):
        return {"text": "Answer it in the Inbox", "to": f"/item/{quote(str(about['entry']), safe='/')}"}
    if part.startswith("block/"):
        block = part.split("/")[1]
        return {"text": f"Its runs: {block}", "to": f"/agents/{quote(block, safe='')}"}
    if part == "emit" and about.get("materialization"):
        proj = str(about["materialization"])
        return {"text": f"Its materialization: {proj}", "to": f"/{quote(proj, safe='.')}"}
    return None


def item_of(part: str) -> str:
    return f"{FAULT}/{part}"


def why_of(e) -> str:
    return (f"{type(e).__name__}: {e}" if isinstance(e, BaseException) else str(e or ""))[:500]


def read_state(state_dir) -> dict[str, dict]:
    """The faults open now, by part: ``{part: {why, since, what, link}}``."""
    try:
        got = json.loads((Path(state_dir) / STATE).read_text())
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


class Faults:
    """The engine's, one for its life: ``failed(part, e)`` and ``ok(part)`` from each place that used to only log."""

    def __init__(self, p, say=None):
        self.p, self.say = p, say or (lambda s: None)
        self.lock = threading.Lock()
        self.open: dict[str, dict] = read_state(p.dir) if getattr(p, "dir", None) else {}

    def failed(self, part: str, e, what: str | None = None, about: dict | None = None) -> bool:
        """``part`` raised ``e`` (or said why): recorded when it starts or its why changes; logged then too. ``what``:
        how the owner reads the part ("emit for materialization deploy"). ``about``: a fault about another object, that
        object: ``about``, its item's id (the fault's page links it), and its own words (``asked``: what it asks,
        ``waits``: why it waits), recorded with the fault. Whether anything was recorded."""
        why, now = why_of(e), time.time()
        with self.lock:
            was = self.open.get(part)
            if was is not None and was.get("why") == why:
                return False
            do = do_of(part, about)
            x = {"part": part, "what": what or part, "why": why, "since": (was or {}).get("since") or now,
                 **{k: v for k, v in (about or {}).items() if v not in (None, "") and k not in ("part", "why", "since")},
                 **({"do": do} if do else {})}
            self.open[part] = x
            self._write()
        self.say(f"{what or part}: {why}")
        self._record("changed" if was is not None else "started", part, x)
        return True

    def ok(self, part: str) -> bool:
        """``part`` succeeded: a fault open on it is cleared (recorded, with how long it lasted)."""
        if part not in self.open:                       # (the common case: read without the lock)
            return False
        with self.lock:
            x = self.open.pop(part, None)
            if x is None:
                return False
            self._write()
        lasted = round(time.time() - float(x.get("since") or time.time()), 3)
        self.say(f"{x.get('what') or part}: recovered after {lasted:g} s")
        self._record("cleared", part, {**x, "lasted": lasted})
        return True

    def _record(self, step: str, part: str, data: dict) -> None:
        try:
            self.p.events.add(f"{FAULT}.{step}", item=item_of(part), source=SOURCE, data=data)
        except Exception as e:                          # noqa: BLE001  (noting a fault never makes another)
            self.say(f"{part}: its fault could not be recorded: {type(e).__name__}: {e}")

    def _write(self) -> None:
        d = getattr(self.p, "dir", None)
        if d is None:
            return
        path = Path(d) / STATE
        try:
            if not self.open:
                path.unlink(missing_ok=True)
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps(self.open))
            os.replace(tmp, path)
        except OSError:
            pass


def rows(open_: dict[str, dict]) -> list[dict]:
    """The open faults (``read_state``) as the page's fault rows: what, since when, why, linked to its history."""
    from urllib.parse import quote
    out = []
    for part, x in sorted(open_.items()):
        since = time.strftime("%H:%M", time.localtime(float(x.get("since") or time.time())))
        out.append({"level": "bad", "what": f"engine {x.get('what') or part}", "fault": part,
                    "link": f"/item/{quote(item_of(part), safe='/')}",
                    "says": f"{x.get('what') or part} failing since {since}: {x.get('why')}"})
    return out
