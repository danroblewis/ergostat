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


def bind(text: str, values: dict) -> dict:
    """The page's words for one saved query on Story 1: ``$row`` is what the query's step takes (a goal after ``goal``,
    a part id after ``where id =`` or ``keep``)."""
    v = dict(values)
    if re.search(r"\b(asked|answered|subject)\b", text):     # (an Inbox entry's page: its item is the entry)
        from .worlds import ENTRY
        v["item"] = ENTRY
    if "goal $row" in text:
        v["row"] = "tasks-running-held"
    elif "keep $row" in text:
        v["row"] = "block.stopper"
    elif "$row" in text:
        v["row"] = "projection.task"
    v.setdefault("look", v.get("item"))
    v.setdefault("state", "running")
    v.setdefault("with", "cluster")
    v.setdefault("compared", "yes")
    v.setdefault("show", "block")
    return v
