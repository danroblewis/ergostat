"""Every model query saved in the repository: the page designs (ergostat/web/ui/src/lib/designs/*.json), the presets
(ergostat/web/presets.yaml), the templates (ergostat/library/templates), the factory's model (dev/model) and the
examples. A model query is a ``model:`` value with a pipe in it (a template's ``model: haiku`` is an AI model's name).

``saved()`` maps each distinct query (its text with whitespace folded) to the places it is saved, each as
``FILE: key > key > ...`` (a design's page and panel), so a changed answer names the page that shows it."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WHERE = ("ergostat/web/ui/src/lib/designs", "ergostat/web/presets.yaml", "ergostat/library/templates", "dev/model",
         "examples")


def _walk(o, path: list[str], f: str, out: dict[str, set[str]]) -> None:
    if isinstance(o, dict):
        name = o.get("title") or o.get("name") or o.get("id")
        for k, v in o.items():
            if k == "model" and isinstance(v, str) and "|" in v:
                at = " > ".join([*path, str(name)] if name and not isinstance(name, (dict, list)) else path)
                out.setdefault(" ".join(v.split()), set()).add(f"{f}: {at}")
            else:
                _walk(v, [*path, str(k)], f, out)
    elif isinstance(o, list):
        for i, x in enumerate(o):
            _walk(x, path, f, out)


def saved() -> dict[str, list[str]]:
    import yaml
    out: dict[str, set[str]] = {}
    for w in WHERE:
        p = ROOT / w
        files = [p] if p.is_file() else sorted(x for x in p.rglob("*") if x.suffix in (".json", ".yaml", ".yml"))
        for f in files:
            try:
                text = f.read_text(encoding="utf-8")
                docs = [json.loads(text)] if f.suffix == ".json" else list(yaml.safe_load_all(text))
            except Exception:                    # (a file that is not data: a template's own text, a fixture)
                continue
            for d in docs:
                _walk(d, [], str(f.relative_to(ROOT)), out)
    return {q: sorted(v) for q, v in sorted(out.items())}


# a design's page (designs/*.json: pages > NAME, items > MATERIALIZATION, lists > MATERIALIZATION) as the page kind its $slice is
# read on (``page_of``), and the materializations an item page of Story 1 is drawn for (the item its address names)
def page_of(source: str) -> str | None:
    """The page a saved query is drawn on, from its place (``FILE: pages > goal > panels > ...``): ``goal``, ``item``,
    ``item:ergostat.inbox`` (an item page of that materialization), ``materialization:ergostat.ladder``; None outside a design."""
    if "/designs/" not in source or ": " not in source:
        return None
    path = source.split(": ", 1)[1].split(" > ")
    if len(path) < 2:
        return None
    sect, name = path[0], path[1]
    return name if sect == "pages" else f"item:{name}" if sect == "items" else f"materialization:{name}" if sect == "lists" \
        else None


def pages_of(sources: list[str]) -> list[str | None]:
    """The distinct pages a saved query is drawn on (a ``$slice`` query is one golden a page: its slice is the page's)."""
    return sorted({page_of(s) for s in sources}, key=lambda x: x or "")


def slice_on(page: str | None, values: dict, spec=None) -> tuple[str | None, dict]:
    """``$slice`` on ``page`` of Story 1, as the browser binds it at the top level (modelquery/slices.py ``slice_of``),
    and the page's words that go with it (an item page's item). ``spec``: the model's, so a page of one of ergostat's
    own things starts from ``ergostat`` as the server's does (slices.py ``own_thing``)."""
    from ergostat.modelquery.slices import slice_of
    v = dict(values)
    kind, _, of = (page or "overview").partition(":")
    if kind in ("goals", "agents"):
        r = {"kind": "dashboard", "name": kind}
    elif kind in ("goal", "agent"):
        r = {"kind": kind, "name": v.get(kind)}
    elif kind == "materialization":
        v["materialization"] = of or v.get("materialization")
        r = {"kind": "materialization", "name": v["materialization"]}
    elif kind in ("item", "session"):
        if kind == "session":
            v["item"] = v.get("session")
        if of:
            from .worlds import ENTRY
            v["materialization"] = of
            v["item"] = {"ergostat.inbox": ENTRY}.get(of) or v.get(f"item:{of}") or v.get("item")
        r = {"kind": "item", "id": v.get("item")}
    else:
        r = {"kind": "system"}
    return slice_of(r, spec), v


def bind(text: str, values: dict, page: str | None = None, spec=None) -> dict:
    """The page's words for one saved query on Story 1: ``$row`` is what the query's step takes (a goal after ``goal``,
    a part id after ``where id =`` or ``keep``); ``$slice`` the slice of the page it is drawn on (``page``)."""
    v = dict(values)
    if page is not None or "$slice" in text:          # (the page's words: an item page's item, a list's materialization)
        got, v = slice_on(page, v, spec)
        if "$slice" in text:
            v["slice"] = got
    if re.search(r"\b(asked|answered|subject)\b", text):     # (an Inbox entry's page: its item is the entry)
        from .worlds import ENTRY
        v["item"] = ENTRY
    if "goal $row" in text:
        v["row"] = "tasks-running-held"
    elif re.search(r"keep \$row \| (show name, title|moves|states)", text):     # (a materialization's row: the overview's)
        v["row"] = "materialization.task"
    elif "keep $row" in text:
        v["row"] = "block.stopper"
    elif "$row" in text:
        v["row"] = "materialization.task"
    v.setdefault("look", v.get("item"))
    v.setdefault("state", "running")
    v.setdefault("with", "cluster")
    v.setdefault("compared", "yes")
    v.setdefault("show", "block")
    return v
