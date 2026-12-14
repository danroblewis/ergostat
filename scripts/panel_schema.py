"""Write the panel part of schema/ergostat.schema.json from the kinds of panel the model checks
(ergostat/spec/dashboards.py: KINDS, NEEDS, PANEL_KEYS), so the schema and `ergostat check` never disagree on which
kinds there are and which keys each takes. Run after adding a kind: uv run python scripts/panel_schema.py"""

from __future__ import annotations

import json
from pathlib import Path

from ergostat.spec import dashboards as d

SCHEMA = Path(__file__).resolve().parent.parent / "schema" / "ergostat.schema.json"
TEXT = {"type": "string", "minLength": 1}
FLAG = {"type": "boolean"}
NAMES = {"oneOf": [{"type": "string"}, {"type": "array", "minItems": 1, "items": {"type": "string"}}]}
OLD = ("kind", "kinds", "per_kind",   # the names a materialization was written under before (2026-11-26): gone
       "goals", "columns", "show",      # the deleted goals and attention kinds' own (round 4)
       "match", "about", "machine", "remote", "sessions", "runs", "window", "from", "to", "filter")   # the events kind's (round 7)
# the parameters the newer kinds take (the older ones' are in the schema already): each one's type
PARAMS = {
    "why": TEXT,                                                          # why its query is written so, never drawn (12.8)
    "name": TEXT,                                                         # its heading (model-algebra.md 13.1, D16; title: the old word)
    "fit": FLAG, "quiet": FLAG, "none_is_answer": FLAG, "counts": FLAG,
    "says": {"anyOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}},   # the line under its heading, from its answer
                       {"type": "object"}]},                                        # (7059b8d79: {column}, a list tried in order, or {text, query, from, row})
    "agent": {"anyOf": [{"$ref": "#/$defs/name"}, {"const": "$agent"}]},     # $agent: the page's address's (page: agent)
    "item": TEXT, "q": TEXT, "sort": TEXT, "history": TEXT, "field": TEXT,
    "query": {"oneOf": [TEXT, {"type": "object"}, {"type": "array", "minItems": 1, "items": {"type": "object"}}]},   # an events
    #   panel's event query (text); a component's SQL, PromQL or preset (one, or a list)
    "draw": {"type": "object"},                                           # a component's options (spec/dashboards.py DRAW)
    "finished": {"enum": ["hide", "waits", "show"]}, "states": {"enum": ["all", "groups"]},
    "per_materialization": {"type": "integer", "minimum": 1, "maximum": 500},
    "materialization": TEXT, "materializations": NAMES,
    "view": {"enum": ["dynamics", "blocks", "process"]}, "controls": FLAG, "compact": FLAG,
    "parts": {"enum": ["stocks", "flows"]}, "options": {"type": "object"},   # options: a chart family's own
    "views": {"oneOf": [{"enum": ["dynamics", "blocks", "process"]},
                        {"type": "array", "minItems": 1, "items": {"enum": ["dynamics", "blocks", "process"]}}]},
    "on": {"type": "object", "propertyNames": {"enum": list(d.ON_EVENTS)}},     # its behaviours (spec/dashboards.py)
    "axis": {"enum": list(d.WORDS_AXIS)}, "live": FLAG,
    "repeat": {"oneOf": [{"type": "string", "pattern": "^(row|\\$[a-z][a-z0-9_]*)$"}, {"type": "object", "required": ["by"]}]},
}


def panel(old: dict) -> dict:
    props = {**{k: v for k, v in old["properties"].items() if k not in OLD}, **PARAMS}
    props["panel"] = {"enum": list(d.KINDS)}
    props["kind"] = {"enum": list(d.KINDS)}                              # (D16: panel:'s new word; the old materialization kind: is gone)
    missing = sorted(set().union(*d.KINDS.values(), d.PANEL_KEYS) - set(props))
    if missing:
        raise SystemExit(f"no type in the schema for: {', '.join(missing)} (add it to PARAMS)")
    rules = []
    for kind, keys in d.KINDS.items():
        then: dict = {"propertyNames": {"enum": sorted(d.PANEL_KEYS | keys, key=lambda k: (k != "panel", k))}}
        if d.NEEDS.get(kind) and kind == "document":    # (its query, or its own words: draw: {text}, a note)
            then = {"anyOf": [{"required": ["query"]}, {"required": ["draw"], "properties": {"draw": {
                "required": ["text"]}}}], **then}
        elif d.NEEDS.get(kind):
            then = {"required": [d.NEEDS[kind]], **then}
        rules.append({"if": {"anyOf": [{"required": ["panel"], "properties": {"panel": {"const": kind}}},
                                       {"required": ["kind"], "properties": {"kind": {"const": kind}}}]}, "then": then})
    # its kind: kind:, panel: (the old word), or inferred from its model query's as (spec/dashboards.py kind_of)
    out = {k: v for k, v in old.items() if k not in ("required", "anyOf")}
    return {**out, "properties": props, "anyOf": [{"required": ["kind"]}, {"required": ["panel"]}, {"required": ["query"]}],
            "allOf": rules}


def dump(v, indent: int) -> str:
    """As the file is written by hand: a value that fits on a line of 120 on one line, else one key or item a line."""
    flat = json.dumps(v, ensure_ascii=False, separators=(", ", ": "))
    if len(flat) + indent <= 120 or not isinstance(v, dict | list) or not v:
        return flat
    pad = " " * (indent + 2)
    if isinstance(v, list):
        return "[\n" + ",\n".join(pad + dump(x, indent + 2) for x in v) + "\n" + " " * indent + "]"
    return "{\n" + ",\n".join(f"{pad}{json.dumps(k)}: {dump(x, indent + 2)}" for k, x in v.items()) + "\n" + " " * indent + "}"


def main() -> None:
    """Only the panel's own text is written again; the rest of the file stays byte for byte."""
    text = SCHEMA.read_text()
    new = panel(json.loads(text)["$defs"]["panel"])
    defs = text.index('"$defs"')
    start = text.index('"panel": {', defs)
    line = text.rfind("\n", 0, start) + 1
    depth, i = 0, text.index("{", start)
    for i in range(i, len(text)):
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        if depth == 0:
            break
    SCHEMA.write_text(text[:start] + '"panel": ' + dump(new, start - line) + text[i + 1:])
    assert json.loads(SCHEMA.read_text())["$defs"]["panel"] == new


if __name__ == "__main__":
    main()
