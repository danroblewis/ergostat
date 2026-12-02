"""Read an event record (JSONL, one ergostat event a line) and flatten each event into scalar fields.

Every event becomes {path: value}: `type`, `source`, `item`, the event's own `id` and `causedby` (the id of the event
that caused it) are fields like any other (`seq` and `time` are kept aside: `time` orders the record); nested objects become
dotted paths (data.detail.instance-id); a list becomes PATH[] holding each scalar element (several values: a list of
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
                walk(f"{path}.{k}" if path else k, x, inlist)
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
