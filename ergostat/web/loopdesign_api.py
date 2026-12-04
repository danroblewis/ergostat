"""``POST /api/loop-design/NAME/VERB`` (docs/bible/proposals/loop-design.md, the action set ``loop-design``): a loop
design's page making a step, by the person signed in (``webaccess.who``; a public reader is refused before this, as
every write). Verbs: ``make`` (a candidate's id: the move in the CLI's words), ``step`` (a move typed), ``back`` (a
step's n), ``expand``. A step never acts on the world: it is tried on the design's test and recorded."""

from __future__ import annotations

import json
from urllib.parse import unquote

from ..webaccess import who


def post(live, path: str, body: bytes) -> tuple[int, dict]:
    from ..loopdesign import DesignError
    from ..loopdesign.page import act
    parts = path.removeprefix("loop-design/").split("/")
    if len(parts) != 2:
        return 404, {"error": "POST /api/loop-design/NAME/VERB"}
    name, verb = unquote(parts[0]), unquote(parts[1])
    try:
        got = json.loads(body or b"{}")
    except ValueError:
        return 400, {"error": "the body is JSON: {id, input}"}
    if not isinstance(got, dict):
        return 400, {"error": "the body is JSON: {id, input}"}
    p = live.get()
    person = who()
    try:
        made = act(p, name, verb, got, "the owner" if person in (None, "", "owner") else person)
    except (DesignError, ValueError) as e:
        return 400, {"error": str(e)}
    return 200, made
