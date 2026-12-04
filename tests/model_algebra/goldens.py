"""Comparing an answer with a golden (goldens/*.json, written by record.py): only the keys the golden holds (what
was the same on two builds of the fixture), and for a changed query, in the direction migration.verdict says."""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent / "goldens"
NUMBERS = ("parts", "total", "rows", "events")


def load(name: str) -> list[dict]:
    return json.loads((HERE / f"{name}.json").read_text(encoding="utf-8"))["queries"]


def ident(e: dict, i: int) -> str:
    q = e["query"].replace(" ", "")
    return f"{i:03}-{q[:60]}"


def _reason(x):
    """An error's reason up to the first quoted value (which may name whichever part came first)."""
    return x.split("(")[0].split("'")[0][:60] if isinstance(x, str) else x


def equal(got: dict, today: dict) -> str | None:
    diff = {k: (got.get(k), v) for k, v in today.items()
            if (got.get(k) != v if k != "error" else _reason(got.get(k)) != _reason(v))}
    return None if not diff else "; ".join(f"{k}: {a!r} against today's {b!r}"[:300] for k, (a, b) in diff.items())


def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def within(got: dict, today: dict, reverse: bool = False) -> str | None:
    """``got`` holds no more than ``today`` (or no less, ``reverse``): its counts and its listed ids."""
    if "error" in got or "error" in today:
        return f"an error: {got.get('error') or today.get('error')}"
    if got.get("shape") != today.get("shape"):
        return f"shape {got.get('shape')} against today's {today.get('shape')}"
    out = []
    for k in NUMBERS:
        a, b = _num(got.get(k)), _num(today.get(k))
        if a is not None and b is not None and (a < b if reverse else a > b):
            out.append(f"{k} {a} against today's {b}")
    for k in ("ids", "nodes", "loops", "series"):
        a, b = got.get(k), today.get(k)
        if isinstance(a, list) and isinstance(b, list):
            extra = set(b) - set(a) if reverse else set(a) - set(b)
            if extra:
                out.append(f"{k} {'lost' if reverse else 'grew'}: {sorted(map(str, extra))[:6]}")
    return "; ".join(out) or None


def judged(e: dict, got: dict, current: bool) -> tuple[str, str | None]:
    """(how it was judged, why it failed or None) for one golden and the answer now."""
    today = e["today"]
    if "unsupported" in got:
        return "unsupported", f"the engine has no form for it: {got['unsupported']}"
    if current or e["expect"] == "same":
        return "same", equal(got, today)
    if e["expect"] == "within":
        return "within", within(got, today)
    if e["expect"] == "beyond":
        return "beyond", within(got, today, reverse=True)
    if e["expect"] == "answers":
        return "answers", (f"still an error: {got['error']}" if "error" in got else None)
    if e["expect"] == "slice":
        return "slice", (None if got.get("shape") == "slice" else f"shape {got.get('shape')}, not the bare slice")
    return "differs", None              # (no direction: compared by hand, the why says where)
