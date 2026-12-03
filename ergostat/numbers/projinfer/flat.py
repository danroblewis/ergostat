"""Read an event record (JSONL, one ergostat event a line) and flatten each event into scalar fields.

Every event becomes {path: value}: `type`, `source`, `item`, the event's own `id` and `causedby` (the id of the event
that caused it) are fields like any other (`seq` and `time` are kept aside: `time` orders the record); nested objects become
dotted paths (data.detail.instance-id), a key the dots cannot say (one with a dot, a bracket or a ~ in it: a
Kubernetes annotation's deployment.kubernetes.io/revision) as one, in bracket form
(data.metadata.annotations['deployment.kubernetes.io/revision']: ``key``, ``split``); a list becomes PATH[] holding each scalar element (several values: a list of
ids is a list of mentions; its first also as PATH[0]), its objects flattened under PATH[].x. A string with / or : in it (an ARN, a URL, a provider
id) also gives PATH~last, its last segment when that looks like an id: an id is found inside another field's value.
Standard library only.
"""

import json
from typing import Iterator

import re

SEP = re.compile(r"[/:]")
DATE = re.compile(r"^\d{4}-\d\d-\d\d")
MAX_LIST = 20          # elements of one list looked at
SKIP = {"seq", "time"}
QUOTED = re.compile(r"\[('(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\")\]")   # a key in bracket form: ['a.b/c']
AWKWARD = re.compile(r"[.\[\]~'\"\\]")


def key(path: str, k) -> str:
    """The path of key ``k`` under ``path``: ``path.k``, or ``path['k']`` when ``k`` holds what a dotted path cannot
    say as one key (a dot, a bracket, a ~, a quote: deployment.kubernetes.io/revision)."""
    k = str(k)
    if AWKWARD.search(k) or not k:
        return f"{path}[{k!r}]"
    return f"{path}.{k}" if path else k


def split(path: str) -> list[str]:
    """A flattened path's parts, split at its dots but never inside a key in bracket form, which is a part of its own
    (``['a.b/c']``, any ``[]``, ``[0]`` or ``~last`` after it kept with it): ``data.labels['app.kubernetes.io/name']``
    is ``data``, ``labels``, ``['app.kubernetes.io/name']``."""
    lits: list[str] = []

    def hold(m):
        lits.append(m.group(0))
        return f".\x00{len(lits) - 1}\x00"
    parts = QUOTED.sub(hold, path).split(".")
    if parts and parts[0] == "" and path.startswith("["):
        parts = parts[1:]
    return [re.sub(r"\x00(\d+)\x00", lambda m: lits[int(m.group(1))], x) for x in parts]


def quoted(part: str) -> str | None:
    """The key a part in bracket form (``['a.b/c']``) names; None for any other part."""
    if QUOTED.fullmatch(part):
        import ast
        return ast.literal_eval(part[1:-1])
    return None


def plain(path: str) -> str:
    """The path with its keys in bracket form left out: what is left says whether it is a list's (``[]``, ``[0]``)
    or an id inside a value (``~``)."""
    return QUOTED.sub("", path)


def flatten(e: dict, drop_item: bool = False) -> dict:
    """The event's fields: {path: value or tuple of values (a list's)}."""
    out: dict = {}

    def put(path, v):
        if path in out:
            prev = out[path]
            out[path] = (prev if isinstance(prev, tuple) else (prev,)) + (v,)
        else:
            out[path] = v

    def walk(path, v, inlist):
        if isinstance(v, dict):
            for k, x in v.items():
                walk(key(path, k), x, inlist)
        elif isinstance(v, list):
            for x in v[:MAX_LIST]:
                walk(path + "[]", x, True)
            if len(v) > 1 and not isinstance(v[0], (dict, list)):
                walk(path + "[0]", v[0], True)     # a list of mentions: its first is often what the event is about
        elif v is None or v == "":
            return
        else:
            if isinstance(v, bool):
                v = str(v).lower()
            put(path, v)
            if isinstance(v, str) and ("/" in v or ":" in v) and " " not in v and len(v) < 200 \
                    and not DATE.match(v):
                last = SEP.split(v.rstrip("/"))[-1]
                if last != v and len(last) >= 6 and any(c.isdigit() for c in last) and any(c.isalpha() for c in last):
                    put(path + "~last", last)     # the id inside an ARN or a URL: i-0abc in aws:///us-east-1a/i-0abc

    for k, v in e.items():
        if k in SKIP or (drop_item and k == "item"):
            continue
        walk(k, v, False)
    return out


def read(path: str, drop_item: bool = False, limit: int | None = None) -> tuple[list[float], list[dict]]:
    """The record's times and flattened events, in record order."""
    times, rows = [], []
    with open(path) as fh:
        for n, raw in enumerate(fh):
            if limit is not None and n >= limit:
                break
            e = json.loads(raw)
            times.append(float(e.get("time") or 0.0))
            rows.append(flatten(e, drop_item))
    return times, rows


def values(v) -> Iterator:
    """A field's values: one, or each of a list's."""
    if isinstance(v, tuple):
        yield from v
    else:
        yield v
