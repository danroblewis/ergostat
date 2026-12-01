"""A role's run inputs, kept for drafting its replacement (docs/proposals/role-decomposition.md §2, *The evidence*).

Kept only while modelling drafts replacements (the modelling template's ``ladder: draft``: its block ``role-drafter``
is in the model) and only for a role a candidate may be drafted for (``eligible``: a block on an AI rung the owner
wrote, standing alone). Each run that ended well: what it was given (its context, as a program block's standard input
has it) and what it made (``effects.of_said``), one file a run under ``STATE/ladder/inputs/ROLE/``, the newest ``MOST``
kept, the older removed as each new one is written. Nothing reads the record to find them."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

MOST = 200                    # a role's runs kept
LARGEST = 64_000              # characters of one run's input kept (a larger one is not kept: said in its place)
DRAFTER = "role-drafter"      # the modelling template's block that drafts candidates (``ladder: draft``)


def folder(p, role: str) -> Path:
    return Path(p.dir) / "ladder" / "inputs" / role


def on(spec) -> bool:
    """Whether modelling drafts replacements (its ``role-drafter`` block, made by the modelling template)."""
    b = spec.blocks.get(DRAFTER)
    if b is None:
        return False
    from ..spec.ir import upkeep_of
    return upkeep_of(spec, b) == "modelling"


def eligible(spec, name: str) -> bool:
    """A role a candidate may be drafted for: a machine block on an AI rung (ai, narrow AI), written by the owner (no
    once template's, so none of modelling's own), no daemon's, and no role's candidate."""
    from ..claims.record import rung_of
    from ..spec.ir import once_made
    from .spec import candidates
    b = spec.blocks.get(name)
    if b is None or not b.machine or b.params.get("daemon") or once_made(spec, b):
        return False
    if rung_of(spec, name) not in ("ai", "narrow-ai"):
        return False
    return name not in candidates(spec)


def wanted(spec, b) -> bool:
    return on(spec) and eligible(spec, b.name)


def keep(p, role: str, run: str, ctx: dict, made: dict, at: float | None = None) -> Path | None:
    """One run's input and what it made, kept; the oldest past ``MOST`` removed. None when its input is too large."""
    at = time.time() if at is None else at
    text = json.dumps({"run": run, "at": at, "role": role, "input": ctx, "made": made}, default=str)
    if len(text) > LARGEST:
        return None
    d = folder(p, role)
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{at:017.6f}-{run[:12]}.json"
    tmp = f.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, f)
    files = sorted(d.glob("*.json"))
    for old in files[:-MOST]:
        try:
            old.unlink()
        except OSError:
            pass
    return f


def kept(p, role: str, most: int = MOST) -> list[dict]:
    """The role's kept runs, oldest first (at most ``most``, the newest)."""
    d = folder(p, role)
    out = []
    for f in sorted(d.glob("*.json"))[-most:] if d.is_dir() else []:
        try:
            x = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(x, dict) and isinstance(x.get("input"), dict):
            out.append(x)
    return out


def count(p, role: str) -> int:
    d = folder(p, role)
    return sum(1 for _ in d.glob("*.json")) if d.is_dir() else 0
