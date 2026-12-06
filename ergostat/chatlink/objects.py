"""What a Claude Code session's tool calls are on, as ergostat names it (claude_objects.py): a Read, Edit or Write
call's file (``file/{owner}/<path>``), the files a Bash command read or changed (``cat``, ``sed -i``, a heredoc:
claude_bash.py), a Bash call's test command (``test/{owner}/<key>``), the todos a TodoWrite moved,
the commit a ``git commit`` made, the pull request ``gh pr create`` opened. The text linker reads these as a call's
items (``cue``, what a text before or after a call is about), as it reads an argument that is an id; the chat's margin
draws the same objects by id (chatnotes.py ``touched``). Read again from the session's own events each time, never
stored; standard library only."""

from __future__ import annotations

import hashlib
import threading

FILES = ("Read", "Edit", "MultiEdit", "Write", "NotebookEdit")


def owner_of(evs: list[dict]) -> str:
    """The session's own key (``cc-1a2b3c4d``, its item ``session/cc-1a2b3c4d``): what its objects' ids carry."""
    s = next((str(e.get("item")) for e in evs if str(e.get("item") or "").startswith("session/")), "")
    return s.split("/", 1)[-1] if s else ""


def workdir_of(evs: list[dict]) -> str:
    for e in evs:
        d = e.get("data") if isinstance(e.get("data"), dict) else {}
        if e.get("type") == "session.started" and d.get("workdir"):
            return str(d["workdir"])
    return ""


_KEPT: dict = {}                 # (the session, its first and last event, how many): what its calls were on
KEPT_MOST = 8                    # sessions kept (a page asks again for the session it shows)
_LOCK = threading.Lock()


def calls_on(evs: list[dict]) -> dict[str, list[str]]:
    """``{tool call id: [item id, ...]}``: the objects each call of the session is on, as claude_objects names them
    (with the session's own key put in for ``{owner}``). A file read again, or a test command run again, is the same
    item each time (claude_objects says news only of a first read: the call is still on its file). Kept for the
    session as it stands (a long session's calls are read once, not each time its chat is asked)."""
    owner = owner_of(evs)
    if not owner or not evs:
        return {}
    key = (owner, evs[0].get("id"), evs[-1].get("id"), len(evs))
    with _LOCK:
        if key in _KEPT:
            return _KEPT[key]
    out = _calls_on(evs, owner)
    with _LOCK:
        while len(_KEPT) >= KEPT_MOST:
            _KEPT.pop(next(iter(_KEPT)))
        _KEPT[key] = out
    return out


def _calls_on(evs: list[dict], owner: str) -> dict[str, list[str]]:
    from .. import claude_objects as co
    cwd = workdir_of(evs)
    st = {**co.fresh(), "by_use": {}, "cwd": cwd}
    out: dict[str, list[str]] = {}
    for e in evs:
        d = e.get("data") if isinstance(e.get("data"), dict) else {}
        if e.get("type") == "claude.tool-use":
            calls = [c for c in d.get("tool_calls") or () if isinstance(c, dict) and c.get("id")]
            for c in calls:
                inp = c.get("input") if isinstance(c.get("input"), dict) else {}
                got: list[str] = []
                name = str(c.get("name") or "")
                path = inp.get("file_path") or inp.get("notebook_path")
                if name in FILES and isinstance(path, str) and path:
                    got.append(f"file/{owner}/{co.path_of(path, st['cwd'] or cwd)}")
                elif name == "Bash" and isinstance(inp.get("command"), str):
                    sig = co.suite_of(inp["command"])
                    if sig:
                        got.append(f"test/{owner}/{hashlib.sha1(sig.encode()).hexdigest()[:8]}")
                if got:
                    out[str(c["id"])] = got
            co.label({"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": c.get("id"), "name": c.get("name"), "input": c.get("input") or {}}
                for c in calls]}}, st)
        elif e.get("type") == "claude.tool-result":
            co.label({"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": r.get("tool_use_id"), "is_error": bool(r.get("error")),
                 "content": str(r.get("text") or "")} for r in d.get("tool_results") or () if isinstance(r, dict)]}}, st)
    for cid, news in st["by_use"].items():               # (todos moved, a commit made, a pull request opened; a file
        for event, item, _ in news:                      #  a Bash command read or changed: claude_bash.py)
            if event.split(".", 1)[0] in ("todo", "commit", "pr", "file"):
                iid = item.replace("{owner}", owner)
                if iid not in out.setdefault(str(cid), []):
                    out[str(cid)].append(iid)
    return out
