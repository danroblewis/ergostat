"""What ``check`` can tell from the model alone about the owner's stories (docs/stories, ``ergostat help stories``): a
built story the model makes impossible, said as a **note** (never an error), each about the part and naming the story.
Only where it is certain from the model and cheap; the rest is the stories' own tests.

- ``sessions-unrelated`` (story 4, an item's work log): a materialization the model declares whose items are AI sessions
  (a field shown as ``claude-session``) relates them to nothing, and nothing relates to them, while the model has
  other materializations: no session of it can be in any item's work log. Said by check only: which item a session worked on
  is in its events or the owner's head, never guessed (``numbers/requests.py``, ``NOT_MODELLING``).

Not told here, and why: story 3 (a goal's loop that stops) is check's own findings already (a goal with nothing acting
for it, a loop that cannot close); story 5 is a mockup; stories 1 and 2 ask nothing a model alone can be missing."""

from __future__ import annotations

from .ir import Spec
from .ir import template_made as _made

CODES = ("sessions-unrelated",)


def _sessions(k) -> bool:
    return "claude-session" in (k.formats or {}).values()


def notes(spec: Spec, say) -> None:
    """Every note: ``say(code, message, where, about)``."""
    own = {n: k for n, k in spec.items.items() if not n.startswith("ergostat.") and k.where is not None and not _made(k)}
    for n, k in own.items():
        if not _sessions(k) or k.relations:
            continue
        if any(not r.kinds or n in r.kinds for o, x in own.items() if o != n for r in x.relations.values()):
            continue                                 # related to from the other side (or by a relation to any)
        others = sorted(o for o, x in own.items() if o != n and not _sessions(x))
        if not others:
            continue
        say("sessions-unrelated", f"materialization {n}: its AI sessions are related to no item, so none is in an item's "
            f"work log (story 4, `ergostat help stories 4`). Declare the relation on the field its events fold naming "
            f"the item a session worked on: `relations: {{FIELD: {{materialization: {others[0]}, inverse: sessions}}}}` "
            f"(docs/MODELLING-WELL.md section 4, *Relate the work to the item it is about*); a session naming no item "
            f"stays in none", k.where, f"materializations.{n}")
