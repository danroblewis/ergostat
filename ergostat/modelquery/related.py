"""An item's related items, read through the relations the model declares, either way (docs/stories/04-item-work-log.md,
gaps 1 to 3): what ``follow`` and ``with`` follow, and an item's work (its sessions and runs) the item page's head
counts.

A relation is named from either side: by the field a materialization declares (a session's ``task``), or by its inverse
(a task's ``sessions``: SPEC §5a, *Relations*), which no materialization declares and ergostat derives. Both are one
lookup of the links the item index keeps both ways (``item_links``, by the item and by the id it names). The runs that
took an item are ``ergostat.run``'s ``item`` from the other side (``runs``), read from ``run_links``, which the index
keeps past the cap on a block's runs, so an old item's runs are still found. Nothing here reads the record."""

from __future__ import annotations

from dataclasses import dataclass

from ..spec.runitems import RUN
from .parse import QueryError

MOST = 200              # the related items one step reads at most, in all; past that it is cut, and said


@dataclass(frozen=True)
class Way:
    """One way materialization ``k``'s items reach a relation's name: ``out`` along a relation it declares (``rel`` its name,
    ``kinds`` the materializations it names, empty for any), or ``in`` along another materialization's (``source``) whose inverse
    is that name."""
    side: str
    rel: str
    kinds: tuple[str, ...] = ()
    source: str = ""


def ways(spec, k: str | None, name: str) -> list[Way]:
    """Each way ``k``'s items reach the relation ``name``: the relation it declares of that name, and each relation of
    another materialization (or of its own) whose inverse is ``name`` and that names ``k`` (or any materialization). None: ``k``
    has no relation of that name either way."""
    items = getattr(spec, "items", None) or {}
    out: list[Way] = []
    kind = items.get(k) if k else None
    r = (getattr(kind, "relations", None) or {}).get(name)
    if r is not None and not r.remote:
        out.append(Way("out", name, tuple(r.kinds)))
    for q, x in items.items():
        for rn, rel in (getattr(x, "relations", None) or {}).items():
            if rel.inverse == name and not rel.remote and (not rel.kinds or (k is not None and k in rel.kinds)):
                out.append(Way("in", rn, (q,), q))
    return out


def names_of(spec, k: str | None) -> list[str]:
    """Every relation's name ``k``'s items can be followed by: its own, and each inverse naming it."""
    items = getattr(spec, "items", None) or {}
    own = list((getattr(items.get(k), "relations", None) or {}) if k else {})
    inv = [rel.inverse for x in items.values() for rel in (getattr(x, "relations", None) or {}).values()
           if not rel.remote and rel.inverse and (not rel.kinds or (k is not None and k in rel.kinds))]
    return list(dict.fromkeys(own + inv))


def refused(spec, k: str | None, name: str, at) -> QueryError:
    return QueryError(f"{name} is not a relation of {k or 'these items'} either way (its relations: "
                      f"{', '.join(names_of(spec, k)) or 'none'})", at)


def _in(ids: list[str], prefix: str) -> tuple[str, dict]:
    params = {f"{prefix}{i}": x for i, x in enumerate(ids)}
    return ", ".join(f":{prefix}{i}" for i in range(len(ids))) or "null", params


def runs_of(a, ids: list[str], most: int = MOST) -> list[tuple[str, str]]:
    """(item, run) of the runs that took each of ``ids``, the newest first: the index's ``run_links`` (kept past the
    cap on a block's runs), one lookup an item."""
    if a.dry or a.p is None or not ids:
        return []
    from ..spec.itemindex import index_for
    try:
        ix = index_for(a.p.events, a.spec, False)
    except Exception as e:                          # (never the answer's undoing)
        a.note(f"runs: the item index could not be read ({type(e).__name__})")
        return []
    if ix is None:
        return []
    with ix.snapshot():
        return [(i, r) for i, r, _ in ix.runs_of(ids, most)]


def materializations_of(a, ids: list[str], prefer=()) -> dict[str, str]:
    """Each of ``ids``' materialization (the item index's; of several, one ``prefer`` names first)."""
    out: dict[str, str] = {}
    for j in range(0, len(ids), 500):
        inside, params = _in(ids[j:j + 500], "pid")
        got = a.sql(f"select id, materialization from item_list where id in ({inside})", params)
        for i, k in (got[1] if got else []):
            if i not in out or (k in prefer and out[i] not in prefer):
                out[i] = k
    return out


def _took_several(a, runs: list[str]) -> set[str]:
    """Those of ``runs`` that took several items (their ``items``: runitems.derive), by id, from the item index."""
    out: set[str] = set()
    for j in range(0, len(runs), MOST):
        part = runs[j:j + MOST]
        params = {"materialization": RUN, **{f"r{i}": x for i, x in enumerate(part)}}
        got = a.sql("select id from item_fields where materialization = :materialization and field = 'items' and id in ("
                    + ", ".join(f":r{i}" for i in range(len(part))) + ")", params)
        out |= {r[0] for r in (got[1] if got else [])}
    return out


def follow(a, rows: list[tuple[str, str | None]], name: str, most: int = MOST) -> tuple[list[tuple[str, str, str]], bool]:
    """The items the relation ``name`` names from each of ``rows`` (``(id, materialization)``), either way, one hop:
    ``(from, id, materialization)`` each, in the order found (a run the newest first), each id once. A row whose materialization has
    no relation of that name reaches nothing. Returns them, and whether ``most`` cut them."""
    out: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    cut = False
    by: dict[str | None, list[str]] = {}
    for i, k in rows:
        by.setdefault(k, []).append(i)
    if name == "sessions" and by.get(RUN):            # (a run that took several items, a resident's round: its
        several = _took_several(a, by[RUN])           #  sessions are each its own item's, reached by that item's own
        by[RUN] = [i for i in by[RUN] if i not in several]   # relation, never every session of the round)

    def add(src: str, i: str, k: str) -> bool:
        nonlocal cut
        if i in seen:
            return True
        if len(out) >= most:
            cut = True
            return False
        seen.add(i)
        out.append((src, i, k))
        return True

    for k, ids in by.items():
        for w in ways(a.spec, k, name):
            if w.side == "in" and w.source == RUN and w.rel == "item":
                for src, run in runs_of(a, ids, most):
                    if not add(src, run, RUN):
                        return out, cut
                continue
            inside, params = _in(ids, "rid")
            if w.side == "out":
                got = a.sql(f"select id, target from item_links where materialization = :rk and relation = :rn and id in "
                            f"({inside})", {"rk": k, "rn": w.rel, **params})
                pairs = [(s, t) for s, t in (got[1] if got else [])]
                ks = materializations_of(a, list(dict.fromkeys(t for _, t in pairs)), w.kinds)
                for s, t in pairs:
                    if not add(s, t, ks.get(t) or (w.kinds[0] if len(w.kinds) == 1 else "")):
                        return out, cut
            else:
                got = a.sql(f"select target, id from item_links where materialization = :rk and relation = :rn and target in "
                            f"({inside}) order by id", {"rk": w.source, "rn": w.rel, **params})
                for t, s in (got[1] if got else []):
                    if not add(t, s, w.source):
                        return out, cut
    if name == "sessions" and RUN in by and a.p is not None and not a.dry:
        # a run links its sessions when it ends; one still running (or one that linked none) has the sessions its start
        # caused (sessionlog.sessions_of: by the run's id, indexed), as a block's runs read them
        from ..sessionlog import sessions_of
        from ..spec.ir import SESSION
        k = next((x for x in (getattr(a.spec, "items", None) or {}) if x == SESSION), SESSION)
        for run in by[RUN]:
            for s in sessions_of(a.p.events, run):
                if not add(run, s, k):
                    return out, cut
    return out, cut


def work_of(a, ids: list[str], materialization_of: dict[str, str] | None = None) -> dict[str, tuple[str, str]]:
    """The work related to ``ids``: the runs that took them (``runs``), then the sessions of them and of those runs
    (``sessions``), each id → (its materialization, the relation it came by). One hop each, as ``with runs | with
    sessions`` reads them."""
    ks = materialization_of if materialization_of is not None else materializations_of(a, ids)
    rows = [(i, ks.get(i)) for i in ids]
    runs, _ = follow(a, rows, "runs")
    got: dict[str, tuple[str, str]] = {i: (k, "runs") for _, i, k in runs}
    sess, _ = follow(a, rows + [(i, k) for _, i, k in runs], "sessions")
    for _, i, k in sess:
        got.setdefault(i, (k, "sessions"))
    return got
