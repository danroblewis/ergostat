"""The presets (ergostat/web/presets.yaml; the Design Bible 4.3, 5.1): named configurations of a component, each its
query in SQL or PromQL text with the page's words it is asked with, and the component's options. ``GET /api/presets``
serves them to the page; a panel names one as its query and the page writes it out (``expand``), as the server does
for ``ergostat check`` and the dashboard's answer. A preset is configuration, not code: nothing here knows one."""

from __future__ import annotations

import functools
from pathlib import Path

from .parse import PARAMS

PATH = Path(__file__).resolve().parent.parent / "web" / "presets.yaml"
SOURCES = ("sql", "promql", "model")   # a query entry's text, by the source it is asked of (model: modelquery/)
DRAWN = {"kind", "role", "unit", "name", "href", "group"}   # how a query's answer is drawn (the Time chart: a series'
#                                            kind, level, rate or count; its response role, r, y, e or u; its unit; its
#                                            name; a counted stat tile's link and group), never sent
ENTRY = {"id", "preset", *SOURCES, "source", "text", "params", "vars", "agg", "hidden", *PARAMS, *DRAWN,
         "design", "version", "move"}         # (design, version: a model query asked of a loop design at a step, loopdesign/page.py)
TEXTS = (*SOURCES, "events", "ergostat")   # a source whose query is text in its own language (the rest: a generator's)


def generator(e) -> bool:
    """Whether a query entry is a generator's (``{source: items, projection, field, ...}``, query/parse.py KEYS: the
    old query panel's shortcuts, kept as written), not text in a source's language."""
    return isinstance(e, dict) and e.get("preset") is None and not any(e.get(s) is not None for s in SOURCES) \
        and e.get("source") is not None and (e.get("source") not in TEXTS or (e["source"] == "events" and e.get("text") is None))


class BadPreset(ValueError):
    """A query entry that names no preset, or one with words it does not take."""


@functools.cache
def presets() -> dict[str, dict]:
    """Every preset by name, as the file declares it: ``about``, ``panel``, ``params``, ``title``, ``note``, ``query``
    (a list of ``{id, source, text}``), ``draw`` and, for a chart, ``form`` and ``options``."""
    import yaml
    raw = yaml.safe_load(PATH.read_text(encoding="utf-8")) or {}
    out = {}
    for name, p in raw.items():
        qs = p["query"] if isinstance(p["query"], list) else [p["query"]]
        out[name] = {"about": " ".join(str(p.get("about") or "").split()), "panel": p["panel"],
                     "params": list(p.get("params") or []), "title": p.get("title") or "", "note": p.get("note") or "",
                     "query": [{"id": str(q.get("id") or i), **_source(q)} for i, q in enumerate(qs)],
                     "draw": p.get("draw") or {}}
    return out


def _source(q: dict) -> dict:
    got = [s for s in SOURCES if q.get(s) is not None]
    if len(got) != 1:
        raise BadPreset(f"a preset's query is sql: or promql:, not {sorted(q)}")
    return {"source": got[0], "text": str(q[got[0]]).strip()}


def entries(v) -> list:
    """A panel's ``query:``, one entry or a list of them."""
    return v if isinstance(v, list) else [v] if v is not None else []


def expand(v) -> list[dict]:
    """A panel's ``query:`` as the queries it asks (``{id, source, text, params}``): a preset's written out with the
    entry's words (those it takes), an entry of ``sql:`` or ``promql:`` text with the page's words it names. Words
    still ``$WORD`` (not taken from an address) are left out, so a query asks with them null."""
    out = []
    for i, e in enumerate(entries(v)):
        if not isinstance(e, dict):
            raise BadPreset(f"query[{i}]: a map: {{sql: ...}}, {{promql: ...}} or {{preset: NAME, ...its words}}")
        if generator(e):                     # its keys as written, but those that say how it is drawn
            out.append({**{k: x for k, x in e.items() if k not in DRAWN and k != "hidden"}, "id": str(e.get("id", i))})
            continue
        if extra := sorted(set(e) - ENTRY):
            raise BadPreset(f"query[{i}]: {extra[0]!r} is not a key of a query (model, sql, promql, preset, id, and the page's "
                            f"words: {', '.join(PARAMS)})")
        words = {k: e[k] for k in PARAMS if k in e}
        words.update(e.get("params") or {})
        words = {k: x for k, x in words.items() if not (isinstance(x, str) and x.startswith("$"))}
        if e.get("preset") is not None:
            p = presets().get(str(e["preset"]))
            if p is None:
                raise BadPreset(f"query[{i}]: {e['preset']!r} is not a preset (known: {', '.join(presets())})")
            if extra := sorted(set(words) - set(p["params"])):
                raise BadPreset(f"query[{i}]: preset {e['preset']} is asked with {', '.join(p['params']) or 'no words'}, "
                                f"not {extra[0]}")
            out += [{**q, "params": words} for q in p["query"]]
            continue
        src = [s for s in SOURCES if e.get(s) is not None]
        if src:
            out.append({"id": str(e.get("id", i)), "source": src[0], "text": str(e[src[0]]), "params": words,
                        **({"agg": e["agg"]} if src[0] == "model" and e.get("agg") is not None else {}),
                        **({k: str(e[k]) for k in ("design", "version", "move") if src[0] == "model" and e.get(k) is not None})})
        elif e.get("source") is not None:
            out.append({"id": str(e.get("id", i)), "source": e["source"], "text": e.get("text"), "params": words,
                        **({"vars": e["vars"]} if e.get("vars") is not None else {})})
        else:
            raise BadPreset(f"query[{i}]: sql:, promql: or preset:")
    return out


def draw_of(v) -> dict:
    """The options a panel's presets give its component (a later one's over an earlier's), under the panel's own."""
    out: dict = {}
    for e in entries(v):
        if isinstance(e, dict) and (p := presets().get(str(e.get("preset")))) is not None:
            out.update(p["draw"])
    return out


def charted(v) -> list:
    """A chart panel's ``queries`` with each entry naming a preset written out as its queries (one: under the entry's
    id; several: ``ID/PART``), each with its words; the other entries as written."""
    out = []
    for i, e in enumerate(v if isinstance(v, list) else []):
        if not (isinstance(e, dict) and e.get("preset") is not None):
            out.append(e)
            continue
        got = expand([{k: x for k, x in e.items() if k not in ("label", "hidden")}])
        own = str(e.get("id", i))
        for q in got:
            out.append({**q, "id": own if len(got) == 1 else f"{own}/{q['id']}",
                        **{k: e[k] for k in ("label", "hidden") if k in e}})
    return out
