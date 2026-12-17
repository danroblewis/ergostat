"""A query of the new language asked of a project: the answer a panel draws (GET /api/query, a model query entry with
``engine: auto`` whose text the new grammar reads: query/engine.py). With no ``as``, the slice picture (picture.view:
the slice-picture component's shape); with ``as X``, the rendering's data (render.draw), drawn by the existing
components. Exact: G is built from the whole store (store.graph_of, as of ``at`` when the query says one); nothing is
sampled or cut but the drawing bounds each rendering names in its notes."""

from __future__ import annotations

import re
import time

from . import picture, render, store
from .evaluate import evaluate
from .parse import QueryError, at_of, parse

WORD = re.compile(r"\$([A-Za-z_][\w-]*)")


def bind(text: str, values: dict) -> str:
    """The page's words (``$system``) and the dashboard's variables put into the text; a word with no value is left
    as written (the parser then says what it cannot read)."""
    return WORD.sub(lambda m: str(values[m.group(1)]) if values.get(m.group(1)) not in (None, "", "__all__")
                    else m.group(0), text)


def ask(p, text: str, values: dict | None = None, since: float | None = None, until: float | None = None,
        live=None, snap=None) -> dict:
    """The answer to ``text`` on project ``p``: the page's window ``[since, until]`` (None: the record's whole extent)
    intersected with every ``during`` in it; ``at`` builds G as of then."""
    t0 = time.time()
    text = bind(text, values or {})
    q = parse(text)
    at = at_of(q)
    g = store.graph_of(p, at)
    t1 = time.time()
    lo, hi = g.extent()
    W = (since if since is not None else lo, until if until is not None else hi)
    now = until if until is not None else time.time()
    ans = evaluate(g, q, now=now, W=W)
    t2 = time.time()
    if q.rendering is None:
        out = picture.view(ans, picture.picture(ans))
    else:
        out = render.draw(ans, q.rendering, live=live, p=p, snap=snap)
        out.pop("marks", None)
    out["timing"] = {"graph": round(t1 - t0, 3), "slice": round(t2 - t1, 3), "draw": round(time.time() - t2, 3),
                     "members": g.n}
    out["engine"] = "slice"
    return _plain(out)


def _plain(x):
    """JSON-able: sets as sorted lists, tuples as lists."""
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    if isinstance(x, (set, frozenset)):
        return sorted((_plain(v) for v in x), key=str)
    if isinstance(x, float) and x != x:
        return None
    return x


__all__ = ["ask", "bind", "QueryError"]
