"""A page's address as the query its ``$slice`` is (docs/proposals/model-algebra.md 12.6), and whether a panel's query
is derived from its page's slice (12.8).

- ``slice_of(resolved)``: what an address resolves to (spec/routes.py ``resolve``) as its slice: a system and its
  overview ``S`` (the top level's ``$system``), its goals ``S | goals``, its agents ``S | blocks``, a goal
  ``S | goal X``, an agent ``S | block X``, a materialization ``S | materialization P``, an item ``S | item ID``.
- ``slice_of_address(spec, path)``: the same from the address itself (``/tasks/goals/tasks-running-held``).
- ``derivation(text, page)``: how a panel's model query stands to its page's slice: ``derived`` (it starts from
  ``$slice``), ``union`` (a group at the start holding ``$slice``: a widening said in the query), ``written out``
  (it starts from what the page's slice is, written in its words: ``$system | goals`` on the goals page, ``all | goal
  $goal`` on a goal's: ``$slice | …`` says the same) or ``off`` (it reads something else: a page wandering off its
  topic, or a union not said). ``check`` names the ``off`` ones (12.8).

``$slice`` is a start bound to the page's query, parsed on its own and evaluated first, never spliced into the
panel's text (answer.py ``evaluate``): its value is the page's address (``/tasks/goals/X``, as the page sends it) or a
query's text."""

from __future__ import annotations

import re

from .parse import Group, Query, QueryError, parse

_WORD = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.\-/:@*?\[\]]*\Z")
# the system's own pages (spec/dashboards.py PAGES) → the step after the system its slice takes
PAGE_STEP = {"goals": "goals", "agents": "blocks"}
# a page of one thing → the singular its slice ends in, and the page's word it names
ONE = {"goal": ("goal", "goal"), "agent": ("block", "agent"), "materialization": ("materialization", "materialization"),
       "item": ("item", "item"), "session": ("item", "session")}


def _name(v: str) -> str:
    from .parse import STEPS
    return v if _WORD.match(v) and v not in STEPS and v != "all" else "'" + v.replace("'", "''") + "'"


def own_thing(spec, kind: str, name: str) -> bool:
    """A part (goal, block or agent, materialization, stock, flow, auxiliary) that is ergostat's own (select.OWN): a
    query about it alone starts from ``ergostat`` (a page of it from ``(all; ergostat)``: what it touches may be the
    user's), since ``all`` and ``$system`` leave it out (owner, 2026-12-16)."""
    if spec is None or not name:
        return False
    from ..fold import upkeep
    if kind == "materialization":
        from .answer import own_materialization
        return name in (getattr(spec, "items", None) or {}) and not own_materialization(spec, name)
    t = {"block": "blocks", "agent": "blocks", "goal": "goals", "stock": "stocks", "flow": "flows",
         "auxiliary": "auxiliaries"}.get(kind)
    got = (getattr(spec, t, None) or {}).get(name) if t else None
    system = getattr(got, "system", None)
    return bool(system) and hasattr(spec, "chain") and any(upkeep(spec, x) for x in spec.chain(system))


# every part: the user's systems and ergostat's own (model-algebra 3.2, 9.1)
EVERY = "(all; ergostat)"


def own_item(spec, item: str) -> bool:
    """An item of one of ergostat's own materializations (its id's first segment: ``ergostat.run/B/ID``): its page
    reads from every part, since what it touched may be the user's (a run's block) and ergostat's (its run)."""
    return own_thing(spec, "materialization", item.split("/", 1)[0])


def start_for(spec, ref: str) -> str:
    """The start a query about one part begins from: ``ergostat`` for one of ergostat's own (own_thing), else ``all``.
    ``ref``: ``kind.name`` (a sensor's, ``sensor.THING.NAME``, by what it measures)."""
    kind, _, name = ref.partition(".")
    if kind == "sensor":
        thing = name.split(".", 1)[0]
        return "ergostat" if any(own_thing(spec, k, thing) for k in ("stock", "flow", "auxiliary")) else "all"
    return "ergostat" if own_thing(spec, kind, name) else "all"


def _in_own(spec, scope) -> bool:
    from .select import inside_own
    return bool(scope) and inside_own(spec, scope)


def slice_of(r: dict | None, spec=None) -> str | None:
    """A resolved address (spec/routes.py ``resolve``) as its page's slice; None for nothing there. ``spec``: to start
    a page of one of ergostat's own things from ``ergostat`` (own_thing)."""
    if not r:
        return None
    s = _name(r.get("scope") or "") if r.get("scope") else ""
    start = s or "$system"
    kind = r.get("kind")
    if kind == "system":
        return start
    if kind == "dashboard":
        if r.get("materialization"):
            if own_thing(spec, "materialization", r["materialization"]) and not _in_own(spec, r.get("scope")):
                start = EVERY
            return f"{start} | materialization {_name(r['materialization'])}"
        step = PAGE_STEP.get(str(r.get("name", "")).rsplit(".", 1)[-1])
        return f"{start} | {step}" if step else start
    if kind in ("goal", "agent", "materialization", "item"):
        word = ONE[kind][0]
        name = r.get("id") if kind == "item" else r.get("name")
        if kind != "item" and own_thing(spec, kind, str(name)) and not _in_own(spec, r.get("scope")):
            s = EVERY                     # (what it touches may be the user's too: every part, as before 2026-12-16)
        if kind == "item" and not s and own_item(spec, str(name)):
            s = EVERY
        return f"{s or 'all'} | {word} {_name(str(name))}"
    return None


def slice_of_address(spec, path: str) -> str | None:
    """An address's page as its ``$slice``'s query (12.6): ``/tasks/goals/X`` → ``tasks | goal X``. None when it
    resolves to nothing (or is the server's own)."""
    from ..spec.routes import kept_table, resolve
    try:
        got = slice_of(resolve(kept_table(spec), path), spec)
    except (KeyError, TypeError, AttributeError):
        got = None
    return got if got is not None else _page_of_one(spec, path)


def _page_of_one(spec, path: str) -> str | None:
    """An address the route table does not name, drawn by the page all the same (Resolve.tsx): an item's page by its id
    (``/item/ID``), and a materialization's list or one of its items under its own name at the top level (ergostat's own,
    ``/ergostat.ladder``, ``/ergostat.run/BLOCK/ID``), which the table names only once it has items."""
    from urllib.parse import unquote
    segs = [unquote(s) for s in path.split("?")[0].split("/") if s]
    if len(segs) >= 2 and segs[0] == "item":
        one = "/".join(segs[1:])
        return f"{EVERY if own_item(spec, one) else 'all'} | item {_name(one)}"
    known = getattr(spec, "items", None) or {}
    if segs and segs[0] in known:
        start = EVERY if own_thing(spec, "materialization", segs[0]) else "all"
        one = "/".join(segs)
        return f"{start} | materialization {_name(segs[0])}" if len(segs) == 1 else \
            f"{EVERY if own_item(spec, one) else 'all'} | item {_name(one)}"
    return None


def page_slice(page: str) -> str:
    """The slice of a page of a kind, written with the page's words (``$system``, ``$goal`` ...), as a design's page
    is drawn for any system or thing: the form ``written out`` is compared with."""
    if page in ONE:
        word, w = ONE[page]
        return f"$system | {word} ${w}"
    step = PAGE_STEP.get(page)
    return f"$system | {step}" if step else "$system"


def _steps_text(text: str, q: Query) -> list[str]:
    return [" ".join(text[s.at[0]:s.at[1]].split()) for s in q.steps]


def _same_start(a: Query, b: Query) -> bool:
    """Two starts the same page reads alike: the same word or variable, ``all`` and ``$system`` alike (a page of one
    thing names it wherever it is)."""
    def key(v):
        return "$system" if v.kind == "var" and v.text == "system" or v.kind == "word" and v.text == "all" else \
            (v.kind, v.text)
    return not isinstance(a.start, Group) and not isinstance(b.start, Group) and key(a.start) == key(b.start)


def derivation(text: str, page: str) -> tuple[str, str]:
    """``(verdict, why)``: how a panel's model query stands to its page's slice (12.8): ``derived``, ``union``,
    ``written out`` or ``off`` (see the module). ``page``: the page's kind (overview, goals, agents, goal, agent,
    materialization, item, session; anything else reads as a system's page). A query that cannot be read is ``off``."""
    try:
        q = parse(text)
    except QueryError as e:
        return "off", f"it cannot be read: {e.reason}"
    if isinstance(q.start, Group):
        if any(not isinstance(m.start, Group) and m.start.kind == "var" and m.start.text == "slice"
               for m in q.start.members):
            return "union", "a group at the start holding $slice: a union, said"
        return "off", "a group at the start without $slice: a union of other slices, not of its page's"
    if q.start.kind == "var" and q.start.text == "slice":
        return "derived", "it starts from $slice"
    want = page_slice(page)
    w = parse(want)
    from .migrate import migrate
    new = migrate(text).new
    # (the same slice in other words: a singular by where (left by the migration's focus rule), the system's parts
    # from all by in $system)
    new = re.sub(r"\|\s*where kind = (goal|block|materialization|item) and name = (\$[A-Za-z_][A-Za-z0-9_-]*)\s*(?=\||$)",
                 r"| \1 \2 ", new)
    new = re.sub(r"^\s*all\s*\|\s*(goals|blocks|stocks|materializations|systems)\s+in \$system\b", r"$system | \1", new)
    try:
        mine = parse(new)
    except QueryError:
        mine, new = q, text
    if not _same_start(mine, w):
        return "off", f"it starts from {text[q.start.at[0]:q.start.at[1]]}, not from its page's slice ({want})"
    have, need = _steps_text(new, mine), _steps_text(want, w)
    if have[:len(need)] == need:
        return "written out", f"it starts from its page's slice written out ({want}): $slice | … says the same"
    if not need:
        return "written out", f"it narrows its page's slice ({want}): $slice | … says the same"
    return "off", f"it reads {' | '.join([text[q.start.at[0]:q.start.at[1]], *have[:len(need)]])}, not its page's " \
                  f"slice ({want})"
