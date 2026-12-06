"""The owner's word on a text link, from the transcript's margin (the Bible proposal textlink-correct.md): ``POST
/api/textlink/correct``, the action set ``correct``. The body ``{session, event, message | thinking, item, says: right
| wrong | undo}`` is recorded as one event, ``ergostat.textlink.corrected`` about the session, made by whoever the page
says is acting (``webaccess.who``). Nothing else: the linker reads these events (``chatlink.corrections``) and the
margin draws what they say; the bench scores the linker by them (research/textlink, source d)."""

from __future__ import annotations

import json

from ..chatlink import CORRECTED, SAYS
from ..webaccess import who

MOST = 300                      # an id's characters at most


def _id(v) -> str | None:
    return v if isinstance(v, str) and 0 < len(v) <= MOST and v.strip() == v and "\n" not in v else None


def post(live, body: bytes) -> tuple[int, dict]:
    try:
        got = json.loads(body.decode() or "null") if body else None
    except (ValueError, UnicodeDecodeError, RecursionError):
        got = None
    if not isinstance(got, dict):
        return 400, {"error": "the body: JSON, {session, event, message | thinking, item, says: right | wrong | undo}"}
    session, event, item, says = _id(got.get("session")), _id(got.get("event")), _id(got.get("item")), got.get("says")
    if not session or not session.startswith("session/"):
        return 400, {"error": "session: the session's id (session/...)"}
    if not event or not item:
        return 400, {"error": "event and item: the text's event and the item its link names"}
    if says not in SAYS:
        return 400, {"error": f"says: one of {', '.join(SAYS)}"}
    where = {k: got[k] for k in ("message", "thinking")
             if isinstance(got.get(k), int) and not isinstance(got.get(k), bool) and got[k] >= 0}
    if len(where) != 1:
        return 400, {"error": "message or thinking (one): the text's index in its event"}
    p = live.get()
    e = p.events.get(event)
    if not e or e.get("id") != event or e.get("item") != session:
        return 404, {"error": f"{event}: no event of {session}"}
    by = who()
    ev = p.events.add(CORRECTED, item=session, source=by,
                      data={"event": event, **where, "item": item, "says": says, "by": by})
    return 200, {"recorded": True, "event": ev["id"], "says": says}
