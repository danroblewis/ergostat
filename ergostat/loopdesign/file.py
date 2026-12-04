"""A loop design written down (docs/proposals/designing-loops-step-by-step.md, 5.1): ordinary model YAML under its own
top key, ``loop-design: NAME`` in place of ``name:``, plus three keys only a design has: ``test:`` (the fixed run every
step is tried on), ``reality:`` (what the design assumes of the world: the valve's agent's dead time, most and ramp, the
sensor's lag, the inputs' noise) and ``stand-ins:`` (what stands in for a part the test cannot run). Those three are
taken off before the rest is compiled as ``ergostat check`` compiles a model, and are never adopted.

The file is ``loop-designs/NAME.loop-design.yaml`` in the project: its top key is not a model's, so ``spec.read`` never
takes it for one, and no ``include:`` reads that folder."""

from __future__ import annotations

import copy
import hashlib
import shutil
import tempfile
import threading
from pathlib import Path

import yaml

from ..durations import DurationError, parse_duration

TOP = "loop-design"
DESIGN_ONLY = ("test", "reality", "stand-ins")
FOLDER = "loop-designs"
SUFFIX = ".loop-design.yaml"
EVERY = 300.0                      # seconds: the test's sensor period when the design does not say (5 minutes)
PASSES = 144                       # the test's length, in controller passes (12 h at 5 minutes)
QUIET = ("no-modelling-loop",)     # findings a design never needs (it is never run as a model)
KEPT = 64                          # compiled designs kept in memory

_LOCK = threading.Lock()
_COMPILED: dict[str, tuple] = {}


class DesignError(ValueError):
    """A design that cannot be read or compiled, in words."""


def path_of(root: Path, name: str) -> Path:
    return Path(root) / FOLDER / f"{name}{SUFFIX}"


def load_text(text: str) -> dict:
    try:
        d = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise DesignError(f"not YAML: {e}") from None
    if not isinstance(d, dict) or TOP not in d:
        raise DesignError(f"a loop design is a map whose first key is {TOP}: NAME")
    return d


class _Dumper(yaml.SafeDumper):
    pass


def _short(dumper, data: dict):
    """A part's map on one line when it is short (``queue: {unit: items, initial: 4}``), as the proposal writes it."""
    flat = all(not isinstance(v, dict | list) or (isinstance(v, list) and all(not isinstance(x, dict | list) for x in v))
               for v in data.values())
    return dumper.represent_mapping("tag:yaml.org,2002:map", data.items(), flow_style=flat and len(str(data)) < 110)


_Dumper.add_representer(dict, _short)


def dump(d: dict, head: str | None = None) -> str:
    order = [TOP, "parameters", "stocks", "auxiliaries", "flows", "goals", "agents", "blocks", *DESIGN_ONLY]
    out = {k: d[k] for k in order if k in d} | {k: v for k, v in d.items() if k not in order}
    text = yaml.dump(out, Dumper=_Dumper, sort_keys=False, width=118, allow_unicode=True, default_flow_style=None)
    return (f"# {head}\n" if head else "") + text


def model_of(d: dict) -> dict:
    """The design as a model: ``name:`` for ``loop-design:``, the design-only keys taken off."""
    m = {"name": str(d.get(TOP) or "design")}
    m |= {k: copy.deepcopy(v) for k, v in d.items() if k != TOP and k not in DESIGN_ONLY}
    return m


def compile_design(d: dict):
    """(spec, errors, warnings): the design compiled as ``ergostat check`` compiles a model (no extreme-conditions
    findings), kept by its text."""
    from .. import spec as S
    text = yaml.safe_dump(model_of(d), sort_keys=False)
    key = hashlib.sha1(text.encode()).hexdigest()
    with _LOCK:
        got = _COMPILED.get(key)
    if got is not None:
        return got
    folder = Path(tempfile.mkdtemp(prefix="ergostat-loop-design-"))
    try:
        (folder / "ergostat.yaml").write_text(text)
        try:
            spec, problems = S.read(folder / "ergostat.yaml", extremes=False)
        except Exception as e:                                # noqa: BLE001 (a design that cannot load: its words)
            got = (None, [f"{type(e).__name__}: {e}"], [])
        else:
            errors = [_said(p) for p in problems if p.level == "error"]
            warns = [_said(p) for p in problems if p.level not in ("error", "note") and p.code not in QUIET]
            got = (None if errors else spec, errors, warns)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    with _LOCK:
        if len(_COMPILED) >= KEPT:
            _COMPILED.pop(next(iter(_COMPILED)))
        _COMPILED[key] = got
    return got


def _said(p) -> str:
    line = getattr(getattr(p, "where", None), "line", None)
    return (f"line {line}: " if line else "") + str(p.message)


def seconds(v, where: str) -> float:
    """A duration as written (``15m``, ``2h``) or a number of seconds."""
    if isinstance(v, int | float) and not isinstance(v, bool):
        return float(v)
    if str(v).strip() in ("0", "0s", "0m", "0h"):
        return 0.0
    try:
        return parse_duration(str(v), where)
    except DurationError as e:
        raise DesignError(str(e)) from None


def goal_of(d: dict, spec=None) -> str:
    """The goal the design is of: ``test.goal`` when written, else its only (or first) goal."""
    t = d.get("test") or {}
    if t.get("goal"):
        return str(t["goal"])
    goals = list((d.get("goals") or {}))
    if not goals:
        raise DesignError("a loop design needs a goal")
    return goals[0]


def refs(v) -> list[str]:
    """The references a block's ``in:`` or ``out:`` holds, as written."""
    if v is None:
        return []
    if isinstance(v, str):
        return [v]
    if isinstance(v, list):
        return [str(x) for x in v]
    if isinstance(v, dict):
        return [str(x) for x in v.values()]
    return []
