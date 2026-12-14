"""What the new design does to a query written today (docs/proposals/model-algebra.md sections 5.4, 6.2, 7.5, 12 and
16): ``verdict(text)`` says whether it **keeps** its answer, **changes** it, or is **dropped**, the direction of a
change where the doc gives one, and why, with the section.

``expect`` is what an engine other than today's is held to for a changed query (test_goldens, test_saved):

- ``same``: the answer's essentials equal today's (a keep; a rename whose old word stays an alias);
- ``within``: what it holds is within today's (a narrowing replaces a widening, or a conversion reads only the slice's
  cover): **a page shows less**;
- ``beyond``: what it holds includes today's (the cover reads more: a goal's items' events, every source);
- ``answers``: today it is an error, and the new design answers it;
- ``differs``: the doc changes it with no direction (a process view's materializations), compared by hand;
- ``slice``: no ``as`` on a slice: the bare slice (12), on the Query page only.
"""

from __future__ import annotations

import re

from .spelling import EXPAND, SELECTING, split

DRAWINGS = ("dynamics", "control", "process", "blocks", "diagram")


def _as(steps: list[str]) -> str | None:
    last = steps[-1]
    return last.split()[1] if last.startswith("as ") and len(last.split()) > 1 else None


def _first_conversion(steps: list[str]) -> int | None:
    for i, s in enumerate(steps[1:], 1):
        if s.split(" ", 1)[0] in EXPAND:
            return i
    return None


def verdict(text: str) -> dict:
    """``{"verdict", "expect", "why"}`` for a query in today's words."""
    steps = split(text)
    shape = _as(steps)
    conv = _first_conversion(steps)
    words = [s.split(" ", 1)[0] for s in steps]
    narrowed = len(steps) > (2 if shape else 1) and (conv is None or conv > 1)
    # 5.4 item 1, 6.2: loops before a drawing or a select step widens today; it becomes the narrowing loops through
    for i, w in enumerate(words):
        if w == "loops" and i + 1 < len(steps):
            nxt = steps[i + 1]
            if nxt.split(" ", 1)[0] in SELECTING or nxt.startswith("as ") and _as([nxt]) in DRAWINGS:
                return {"verdict": "changes", "expect": "within",
                        "why": "loops before a drawing widens today; loops through narrows (5.4 item 1, 6.2)"}
            return {"verdict": "keeps", "expect": "same",
                    "why": "loops as a listing is renamed feedback; the old word an alias for one release (D2, 16)"}
    # 5.4 item 2: first and sort on parts turn a slice into rows today
    if conv is None and shape in DRAWINGS and any(w in ("first", "sort") for w in words[1:-1]):
        return {"verdict": "changes", "expect": "answers",
                "why": "first and sort on parts stay a slice, so a drawing follows them (5.4 item 2)"}
    # 5.4 item 4: costs ignores the slice today
    if "costs" in words:
        i = words.index("costs")
        if steps[0] == "$system" and i == 1:
            return {"verdict": "keeps", "expect": "same",
                    "why": "costs from $system: the slice it narrows to is the one it read (5.4 item 4, 16)"}
        return {"verdict": "changes", "expect": "within",
                "why": "costs reads the blocks and daemons the slice covers, not the whole model (5.4 item 4)"}
    # 4.3, 4.5, D3: events on a slice read the slice's cover
    if "events" in words:
        i = words.index("events")
        before = words[1:i]
        if conv == i:                                   # (events right on a slice, not on rows)
            if steps[0] == "all" and i == 1:
                return {"verdict": "changes", "expect": "beyond",
                        "why": "all covers every event, the engine's and the session hook's too (4.5)"}
            if "goal" in before or "materialization" in before or "about" in before:
                return {"verdict": "changes", "expect": "beyond",
                        "why": "a goal's or a materialization's events include the events folded into its items (4.3, D3)"}
            if "item" in before:
                return {"verdict": "changes", "expect": "within",
                        "why": "item X narrows the restriction to X: its own events, not its blocks' (4.7)"}
            return {"verdict": "keeps", "expect": "same",
                    "why": "events of blocks: a block's cover is the events it recorded, as today (4.2, 16)"}
    # 5.4 item 7: readers on more than one item
    if "readers" in words:
        i = words.index("readers")
        if "items" in words[:i] and "item" not in words[:i] and "where id =" not in text:
            return {"verdict": "changes", "expect": "answers",
                    "why": "readers takes up to 50 items, not one (5.4 item 7)"}
    # 5.4 item 8: as process draws the materializations the slice covers
    if shape == "process" and narrowed:
        return {"verdict": "changes", "expect": "differs",
                "why": "as process draws the materializations the slice covers, not those counting its stocks (5.4 item 8)"}
    # 5.4 item 9: all | as dynamics is opened
    if shape == "dynamics" and steps[0] == "all" and not narrowed:
        return {"verdict": "changes", "expect": "beyond",
                "why": "all is opened in all three views; fold modelling folds it (5.4 item 9)"}
    # 12: no as on a slice renders the bare slice
    if shape is None and conv is None:
        return {"verdict": "changes", "expect": "slice",
                "why": "no as on a slice renders the whole slice, bounded, on the Query page (12, D8)"}
    if "union" in words:
        return {"verdict": "dropped", "expect": "differs", "why": "union (Q) was never built: a group (9.1)"}
    why = "the steps keep their meaning"
    if re.search(r"where kind\s*(=|in)", text):
        why = "where kind = … is an alias for good; the noun is suggested (D13, 7.5)"
    elif "drop where internal" in text:
        why = "drop where internal is an alias of drop internal (7.5, 16)"
    return {"verdict": "keeps", "expect": "same", "why": why}
