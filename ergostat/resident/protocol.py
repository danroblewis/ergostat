"""A resident's reply read as its protocol (``wrapper.PROTOCOL``): the JSON lines it ends a turn with (``status``,
``ask``, ``answer``, ``claim``) and the words around them. One reader, for the wrapper (which turns the lines into the
run's claims, decisions, asks and answers: ``wrapper.translate``) and for the page (the Transcript draws them as what
they say, not as JSON: ``modelquery/answer.py`` ``transcript``)."""

from __future__ import annotations

import json

KINDS = ("status", "ask", "answer", "claim")
STATES = ("done", "waiting", "declined")
SAYS_MAX = 500


def read(raw: str) -> dict | None:
    """The JSON object a line of the reply is, or None (words, or JSON that is not an object)."""
    s = (raw or "").strip()
    if not s.startswith("{"):
        return None
    try:
        obj = json.loads(s)
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def status(obj: dict) -> tuple[str, dict] | None:
    """A ``status`` line's item and what it said of it (``is``, and its ``state``, ``on`` and ``says`` when given), or
    None when it is not one that can be read (no item, or ``is`` not done, waiting or declined)."""
    st = obj.get("status") if isinstance(obj, dict) else None
    if not isinstance(st, dict):
        return None
    it, how = str(st.get("item") or ""), str(st.get("is") or "")
    if not it or how not in STATES:
        return None
    return it, {"is": how, **{k: str(st[k])[:SAYS_MAX] for k in ("state", "on", "says") if st.get(k)}}


def words(item: str, rec: dict) -> str:
    """A status in words, as its claim or its decision says it."""
    return (f"{item}: {rec['is']}" + (f" on {rec['on']}" if rec.get("on") else "")
            + (f", now {rec['state']}" if rec.get("state") else "") + (f": {rec['says']}" if rec.get("says") else ""))[:SAYS_MAX]


def reply(text: str) -> dict | None:
    """A reply as the page draws it: its words (``prose``, every line that is not a protocol line, in order) and its
    protocol lines (``lines``, each ``{"kind", "raw", ...}``: a status its ``item``, ``is``, ``state``, ``on``,
    ``says``; an answer its ``message`` and ``says``; an ask its ``item`` and ``question``; a claim its ``says`` and
    ``about``). None when it has no protocol line. A line that does not read as one stays in the words, as written."""
    prose, lines = [], []
    for raw in (text or "").splitlines():
        obj = read(raw)
        line = None
        if obj is not None:
            if (s := status(obj)) is not None:
                line = {"kind": "status", "item": s[0], **s[1]}
            elif isinstance(obj.get("answer"), dict) and str(obj["answer"].get("says") or "").strip():
                a = obj["answer"]
                line = {"kind": "answer", "says": str(a["says"]), **({"message": str(a["message"])} if a.get("message") else {})}
            elif isinstance(obj.get("ask"), dict) and str(obj["ask"].get("question") or "").strip():
                a = obj["ask"]
                line = {"kind": "ask", "question": str(a["question"]), **({"item": str(a["item"])} if a.get("item") else {})}
            elif isinstance(obj.get("claim"), dict) and str(obj["claim"].get("says") or "").strip():
                c = obj["claim"]
                line = {"kind": "claim", "says": str(c["says"]),
                        **({"about": c["about"]} if isinstance(c.get("about"), str) else {})}
        if line is None:
            prose.append(raw)
        else:
            lines.append({**line, "raw": raw.strip()})
    if not lines:
        return None
    return {"prose": "\n".join(prose).strip("\n"), "lines": lines}
