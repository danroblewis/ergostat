"""The two spellings of a model query: today's (ergostat/modelquery at bdc68adb8) and the model algebra's
(docs/proposals/model-algebra.md, revision 4, section 20.1).

- ``rewrite(old)`` is the migration (sections 7.5 and 16): a saved query in today's words to the new words. Its one
  implementation is ``ergostat.modelquery.migrate`` (the rules, one per row of the doc's tables, each named, so a saved
  query says which rules it used); it is re-exported here for the corpus.
- ``downgrade(new)`` is the other way, for the adapter that runs the corpus against today's engine: a query in the new
  words to today's, or ``Unsupported`` when today's language has no form for it (a group, a sub-query, a time step, a
  fork, a bare slice ...). It is a test aid, not part of the language.

Both work on the text, step by step (a step is the text between top-level pipes). Neither is a parser: they handle the
forms the corpus and the saved queries use, and say ``Unsupported`` (downgrade) or leave a step alone (rewrite) for the
rest."""

from __future__ import annotations

import re

from ergostat.modelquery.migrate import (DRAWINGS, EXPAND, KIND_NOUN, NOUN_KIND, READINGS, RUNGS, SELECTING,  # noqa: F401
                                         SINGULAR, STATES, join, migrate, rewrite, split)

TIME_WORDS = ("during", "since", "between")
NEW_ONLY = ("unexplained", "shared", "overlap", "against", "feedback", "count", "rate", "sum", "mean", "min", "max",
            "p50", "p90", "say", "has", "lacks", "moved")       # (section 21's steps)


class Unsupported(Exception):
    """A query in the new words that today's language cannot say."""


def _word(step: str) -> str:
    return step.split(" ", 1)[0] if step else ""


# ---------------------------------------------------------------- the other way: the new words to today's
def _cond_of_qualities(words: list[str]) -> list[str]:
    """Qualities after a noun as today's conjuncts."""
    out: list[str] = []
    i = 0
    while i < len(words):
        w = words[i]
        neg = False
        if w == "not":
            neg, i = True, i + 1
            w = words[i]
        if w == "in":
            out.append(f"scope {'!=' if neg else '='} {words[i + 1]}")
            i += 2
            continue
        vals = [v for v in w.split(",") if v]
        while words[i].endswith(",") and i + 1 < len(words):
            i += 1
            vals += [v for v in words[i].split(",") if v]
        if all(v in STATES for v in vals):
            c = f"state = {vals[0]}" if len(vals) == 1 else f"state in ({', '.join(vals)})"
        elif all(v in RUNGS for v in vals):
            c = f"rung = {vals[0]}" if len(vals) == 1 else f"rung in ({', '.join(vals)})"
        elif len(vals) == 1 and vals[0] in READINGS:
            c = vals[0]
        else:
            raise Unsupported(f"{w!r} is not a quality word")
        out.append(f"not ({c})" if neg else c)
        i += 1
    return out


def _noun_cond(step: str) -> str | None:
    """``goals stuck`` as ``kind = goal and state = stuck``; None when the step does not start with a noun."""
    m = re.match(r"((?:[a-z]+)(?:\s*,\s*[a-z]+)*)(.*)", step)
    nouns = [n.strip() for n in m[1].split(",")]
    if not all(n in NOUN_KIND for n in nouns):
        return None
    kinds = [NOUN_KIND[n] for n in nouns]
    head = f"kind = {kinds[0]}" if len(kinds) == 1 else f"kind in ({', '.join(kinds)})"
    rest = m[2].replace(",", ", ").split()
    words = []
    for w in rest:                                 # (a comma joins values: "stuck, correcting")
        if w == ",":
            words[-1] += ","
        else:
            words.append(w)
    return " and ".join([head, *_cond_of_qualities(words)])


def downgrade(new: str) -> str:
    """A query in the new words as today's engine reads it, or ``Unsupported``."""
    if new.lstrip().startswith("("):
        raise Unsupported("a group at the start (9.1)")
    steps = split(new)
    out = [steps[0]]
    rows = False
    rendered = False
    for s in steps[1:]:
        w = _word(s)
        if s.startswith("("):
            raise Unsupported("a group after a pipe (9.7)")
        if w == "as" and s.split()[1:2] == ["of"]:
            raise Unsupported("as of (11)")
        if w == "as" and s.startswith("as ("):
            raise Unsupported("a fork, as (…) (9.8)")
        if w in TIME_WORDS or w in NEW_ONLY:
            raise Unsupported(f"{w} (new)")
        if "(" in s and re.search(r"\b(in|drop|through)\s*\(\s*(all|\$|\()", s) or re.match(r"(in|drop)\s*\(", s):
            raise Unsupported("a sub-query (9.3, 9.4)")
        if s.startswith("loops through"):
            raise Unsupported("loops through (6.2)")
        if w == "as":
            rendered = True
            out.append(s)
            continue
        if not rows:
            c = _noun_cond(s)
            if c is not None:
                out.append(f"where {c}")
                continue
            if w == "drop" and not s.startswith(("drop where", "drop edges")):
                c = _noun_cond(s[5:].strip())
                if c is None:
                    c = " and ".join(_cond_of_qualities(s[5:].split()))
                out.append(f"drop where {c}")
                continue
            if w == "system":
                out.append(f"where in {s.split()[1]}")
                continue
            if w == "block":
                raise Unsupported("block B (7.2: the block and the roles it fills)")
            if w in SINGULAR and " in (" in s:
                raise Unsupported("a singular from a sub-query (9.4)")
        if w in EXPAND:
            rows = True
        out.append(s)
    if not rendered and not rows:
        raise Unsupported("a bare slice: no as (12)")
    return join(out)
