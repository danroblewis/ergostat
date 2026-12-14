"""The whole-model dry run: the hard interlock before modelling writes any change to the model's files (the owner,
2026-12-02: modelling may delete and modify materializations, stocks and flows, but safely; "it must be impossible for
modelling to write YAML that does not compile or check").

A change's new texts are put over the model's files **in memory** (``spec.load.texts``: every other file read as it is
on disk, so the whole model, every include and template use, is what is compiled), and the model is:

1. **compiled** as the engine compiles it (``spec.read``'s errors: the compiler's, two parts' PromQL names that cannot
   be kept apart, things with no address);
2. **checked** as ``ergostat check`` checks it: its errors, and a metric name the model's parts would now take from a
   sensor's free series (``metric-clash``, when there is a metrics store);
3. its **dependents** resolved: every stock, flow and auxiliary counting a materialization's items, every goal on them, and
   every dashboard and page naming a materialization still find it (a materialization taken away while something still reads
   it; a state a sensor counts taken from its materialization's states).

Anything in 2 that the model as it is did not have already (an error is the same error wherever it is written:
``modelwrite.key``), and anything in 3, refuses the change with the reasons (``Refused``), and nothing is written. A
model that had errors already may be written when the change adds none (an undoing takes them away: ``undo.py``).

``modelwrite.write`` runs this before it writes a byte (and reads the model back after, as a second check), so every
writer of the model's files on modelling's behalf (a change accepted, a loop's offer, an undoing) passes it;
``improve.validate`` runs it when a change is proposed, so a change that would fail it is refused at once, saying
why, and never waits in the queue. Standard library only; one compile of the model before (kept while its files are
unchanged) and one after: never the record."""

from __future__ import annotations

import re
import threading
from pathlib import Path


class Refused(Exception):
    """The dry run refused the change: nothing was written. ``reasons``: each in check's words."""

    def __init__(self, message: str, reasons: list[str]):
        super().__init__(message)
        self.reasons = reasons
        self.errors = reasons                          # modelwrite.Refused's field, for its callers


def compiled(main: Path, texts: dict[str, str] | None = None) -> tuple[object | None, list]:
    """The model compiled from its files as they are, or with ``texts`` (path -> text) in place of theirs, in memory:
    ``(spec or None, errors)``, the errors as ``spec.read`` finds them (``Problem``s)."""
    from ..promnames import names_for
    from ..spec.compile import compile_doc
    from ..spec.load import Problem
    from ..spec.load import load as load_doc
    from ..spec.load import texts as override
    from ..spec.routes import problems as addresses
    with override(texts or {}):
        try:
            doc = load_doc(main)
            spec, problems = compile_doc(doc)
        except Exception as e:                         # unreadable: an error of its own
            return None, [Problem("error", f"the model cannot be read: {type(e).__name__}: {e}", None, "unreadable")]
        try:
            if not any(p.level == "error" for p in problems):
                problems = problems + names_for(spec).problems()
            if not any(p.level == "error" for p in problems):
                problems = problems + addresses(spec)
        except Exception as e:                         # noqa: BLE001 - a check that cannot run is an error, never a pass
            problems = problems + [Problem("error", f"the model cannot be checked: {type(e).__name__}: {e}", None,
                                           "unreadable")]
    return spec, [p for p in problems if p.level == "error"]


_BEFORE: dict = {}                     # the model before, by its files' (path, mtime, size): one compile while unchanged
_LOCK = threading.Lock()


def _stamp(main: Path) -> tuple | None:
    try:
        from ..spec.load import load as load_doc
        files = load_doc(main).files
        return tuple((str(f), Path(f).stat().st_mtime_ns, Path(f).stat().st_size) for f in files)
    except Exception:                                  # noqa: BLE001 - unreadable: compiled again
        return None


def before(main: Path) -> tuple[object | None, list]:
    """The model as its files are now, compiled (kept while none of its files changed)."""
    k = (str(main), _stamp(main))
    with _LOCK:
        got = _BEFORE.get(k) if k[1] is not None else None
    if got is not None:
        return got
    got = compiled(main)
    if k[1] is not None:
        with _LOCK:
            if len(_BEFORE) > 16:
                _BEFORE.clear()
            _BEFORE[k] = got
    return got


def _taken(spec) -> set[str]:
    try:
        from ..promnames import names_for
        return set(names_for(spec).taken)
    except Exception:                                  # noqa: BLE001
        return set()


def clashes(p, before_spec, after_spec) -> list:
    """``check``'s metric-clash errors the change adds: a sensor's free series under a name the model's parts take
    after it and did not before (only then is the metrics store asked). None without a store that answers (the writes
    refuse such a name anyway)."""
    if after_spec is None or p is None:
        return []
    new = _taken(after_spec) - (_taken(before_spec) if before_spec is not None else set())
    if not new:
        return []
    try:
        free = [x for x in _free(p) if x["name"] in new]
        if not free:
            return []
        from ..cli.spec_cmds import clashes as found
        return found(free, after_spec)
    except Exception:                                  # noqa: BLE001
        return []


def _free(p) -> list[dict]:
    m = getattr(p, "measurements", None)
    if m is None or not hasattr(m, "free"):
        return []
    return m.free()


def _materializations(spec) -> set[str]:
    return {n for n in (getattr(spec, "items", None) or {}) if not n.startswith("ergostat.")}


def _readers(spec):
    """``(ref, sensor)`` for every stock, flow and auxiliary counting a materialization's items."""
    for kind, table in (("stock", getattr(spec, "stocks", None)), ("flow", getattr(spec, "flows", None)),
                        ("auxiliary", getattr(spec, "auxiliaries", None))):
        for n, x in (table or {}).items():
            for s in (getattr(x, "sensors", None) or {}).values():
                if getattr(s, "items", None) and s.items.get("kind"):
                    yield f"{kind}.{n}", s


def _named(text: str, name: str) -> int:
    return len(re.findall(rf"(?<![\w.-]){re.escape(name)}(?![\w-])", text))


def dependents(before_spec, after_spec) -> list[str]:
    """What read a materialization before and no longer resolves after: a part counting items of a materialization taken away
    (or of a state taken from it), a goal on such a part, a dashboard or page still naming a materialization taken away.
    Each in a few words."""
    if before_spec is None or after_spec is None:
        return []
    gone = _materializations(before_spec) - _materializations(after_spec)
    out: list[str] = []
    hit: set[str] = set()
    for ref, s in _readers(after_spec):
        kind = s.items.get("kind")
        if kind in gone:
            out.append(f"{ref} counts the items of materialization {kind}, which this change takes away")
            hit.add(ref)
            continue
        k_a = (after_spec.items or {}).get(kind)
        k_b = (before_spec.items or {}).get(kind)
        want = s.items.get("state") or []
        want = [want] if isinstance(want, str) else list(want)
        states_a = list(getattr(k_a, "states", None) or [])
        states_b = list(getattr(k_b, "states", None) or [])
        lost = [w for w in want if states_a and w not in states_a and w in states_b]
        if lost:
            out.append(f"{ref} counts the {kind} items in {', '.join(map(str, lost))}, a state this change takes from "
                       f"materialization {kind}")
            hit.add(ref)
    for g, x in (getattr(after_spec, "goals", None) or {}).items():
        of = str(getattr(x, "of", "") or "")
        if of and any(of == r or of.endswith("." + r.split(".", 1)[1]) for r in hit):
            out.append(f"goal.{g} holds {of}, which no longer resolves")
    if gone:
        for what in ("dashboards", "pages"):
            now, was = getattr(after_spec, what, None) or {}, getattr(before_spec, what, None) or {}
            for n, d in now.items():
                text = repr(d)
                for name in sorted(gone):
                    if _named(text, name) and _named(text, name) >= _named(repr(was.get(n, "")), name) > 0:
                        out.append(f"{what[:-1]} {n} names materialization {name}, which this change takes away")
    return out


def run(p, texts: dict[str, str], main: Path | None = None) -> dict:
    """The change (its files' new texts) dry-run on the whole model in memory: ``{"ok", "reasons", "new_errors",
    "dependents", "after"}`` (``after``: the model it leaves, compiled, or None)."""
    from .modelwrite import new_errors
    main = Path(main or p.model.path)
    spec_b, errs_b = before(main)
    spec_a, errs_a = compiled(main, texts)
    if spec_a is not None and not errs_a:
        errs_a = errs_a + clashes(p, spec_b if not errs_b else None, spec_a)
    new = new_errors(errs_b, errs_a)
    deps = dependents(spec_b, spec_a) if not new else []
    reasons = [str(e) for e in new] + deps
    return {"ok": not reasons, "reasons": reasons, "new_errors": [str(e) for e in new], "dependents": deps,
            "after": spec_a if not errs_a else None}


def said(got: dict, what: str = "the change") -> str:
    """The dry run's refusal in words: the new errors (as check says them), then the dependents left unresolved."""
    out = []
    new, deps = got.get("new_errors") or [], got.get("dependents") or []
    if new:
        out.append(f"the model it leaves would have errors check did not have before ({len(new)}): "
                   + "; ".join(new[:4]) + (f"; and {len(new) - 4} more" if len(new) > 4 else ""))
    if deps:
        out.append(f"what reads its materializations would no longer resolve ({len(deps)}): "
                   + "; ".join(deps[:4]) + (f"; and {len(deps) - 4} more" if len(deps) > 4 else ""))
    return f"{what}: refused by the dry run on the whole model: " + "; and ".join(out)


def require(p, texts: dict[str, str], what: str = "the change", main: Path | None = None) -> dict:
    """``run``, or ``Refused`` with the reasons: the interlock."""
    got = run(p, texts, main)
    if not got["ok"]:
        raise Refused(said(got, what), got["reasons"])
    return got
