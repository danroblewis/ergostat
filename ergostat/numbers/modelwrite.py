"""Every write of the model's files by modelling, through one place (the owner, 2026-12-01: "I have had the modelling
system break my yaml several times"): **modelling never writes a model that has an error check did not have before.**

``write`` is a transaction: the files' new texts written whole (each beside itself, then renamed over), the model read
back as the engine reads it (``spec.read``: the compiler's errors, two parts' PromQL names, things with no address),
and its errors held against those of the files it replaces. Any error that was not there before: every file is put
back as it was, at once, the change is refused saying which error (``Refused``), and a fault is opened
(``ergostat.fault/model-write``) naming the change and the error; the next write that goes through clears it.

An error is the same error before and after when its code, what it is about and its words are, wherever it is written
(an edit moves lines: ``ergostat.yaml:12`` and ``ergostat.yaml:14`` are one place moved). A model that had errors
already may be written when the write adds none (a repair takes them away: ``repair.py``)."""

from __future__ import annotations

import os
import re
from collections import Counter
from pathlib import Path

PART = "model-write"                 # the fault's part: ergostat.fault/model-write
_PLACE = re.compile(r"[\w./-]+\.ya?ml:\d+")


class Refused(Exception):
    """A write that would leave the model with an error it did not have: nothing was written. ``errors``: the new
    errors, in check's words."""

    def __init__(self, message: str, errors: list[str]):
        super().__init__(message)
        self.errors = errors


def errors(main: Path, texts: dict[str, str] | None = None) -> list:
    """The model's errors (``Problem``s) as ``spec.read`` finds them, from the files as they are, or with ``texts``
    (path → text) in place of theirs."""
    from ..promnames import names_for
    from ..spec.compile import compile_doc
    from ..spec.load import load as load_doc
    from ..spec.load import texts as override
    from ..spec.routes import problems as addresses
    with override(texts or {}):
        try:
            doc = load_doc(main)
            spec, problems = compile_doc(doc)
        except Exception as e:                         # unreadable: an error of its own
            from ..spec.load import Problem
            return [Problem("error", f"the model cannot be read: {type(e).__name__}: {e}", None, "unreadable")]
        if not any(p.level == "error" for p in problems):
            problems = problems + names_for(spec).problems()
        if not any(p.level == "error" for p in problems):
            problems = problems + addresses(spec)
    return [p for p in problems if p.level == "error"]


def key(e) -> tuple:
    """An error as itself wherever it is written: its code, what it is about and its words, places taken out."""
    return (getattr(e, "code", ""), getattr(e, "about", ""), _PLACE.sub("@", str(getattr(e, "message", e))))


def new_errors(before: list, after: list) -> list:
    """The errors of ``after`` that ``before`` did not have (as many times as they are new)."""
    had = Counter(key(e) for e in before)
    out = []
    for e in after:
        k = key(e)
        if had[k]:
            had[k] -= 1
        else:
            out.append(e)
    return out


def _put(f: Path, text: str) -> None:
    """A file written whole or not at all, even if the process dies part way: a file beside it, then renamed over."""
    tmp = f.with_name(f".{f.name}.ergostat-tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, f)


def write(p, texts: dict[str, str], what: str, before: list | None = None) -> list:
    """The files' new texts written, or none of them: ``Refused`` (every file put back, a fault opened) when the model
    they leave has an error the model before did not (``before``: its errors, when the caller has them). ``what``: the
    change in a few words, for the fault. Returns the errors the model has after (none, unless it had some before).
    Held under the caller's lock (``proposals.locked``)."""
    main = Path(p.model.path)
    old = {f: Path(f).read_text(encoding="utf-8") for f in texts}
    if before is None:
        before = errors(main)
    try:
        for f, text in texts.items():
            _put(Path(f), text)
        after = errors(main)
        new = new_errors(before, after)
    except BaseException:
        _restore(old)
        raise
    if new:
        _restore(old)
        said = [str(e) for e in new]
        why = (f"{what}: not written, the model it leaves would have errors check did not have before "
               f"({len(said)}): " + "; ".join(said[:4]) + (f"; and {len(said) - 4} more" if len(said) > 4 else ""))
        fault(p, why, what)
        raise Refused(why, said)
    cleared(p)
    return after


def _restore(old: dict[str, str]) -> None:
    for f, text in old.items():
        try:
            _put(Path(f), text)
        except OSError:
            pass


def fault(p, why: str, what: str) -> None:
    """``ergostat.fault/model-write`` opened (or its why changed): a change modelling made would have broken the model."""
    try:
        from ..faults import Faults
        Faults(p).failed(PART, why, "modelling's writes to the model")
    except Exception:                                  # noqa: BLE001  (noting a fault never stops the refusal)
        pass


def cleared(p) -> None:
    """The fault cleared, if it is open: a change written since without breaking the model."""
    try:
        from ..faults import Faults, read_state
        if PART in read_state(p.dir) or _open(p):
            f = Faults(p)
            f.open.setdefault(PART, {"part": PART, "why": "", "since": 0})
            f.ok(PART)
    except Exception:                                  # noqa: BLE001
        pass


def _open(p) -> bool:
    """Whether the fault's item is open in the record (the engine may have written its faults' cache without it)."""
    from ..faults import FAULT, item_of
    got = p.events.query(n=1, item=item_of(PART))
    return bool(got) and str(got[-1].get("type") or "") != f"{FAULT}.cleared"
