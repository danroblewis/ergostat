"""An event's signature, from its values only: what a kind of object's generative model is a model of.

``signature(row, ...)`` gives ``(tokens, dense)``:

- tokens (categorical, present or not): ``f=`` its family (the values of its source and type), ``w=`` each short
  word it holds (a state, a verb, a template's id: never an id or a number), ``s=`` the shapes of its values and how
  many of each (log 2 bins), ``o=`` each kind of object whose ids it names (a value among the kind's known keys),
  ``g=first`` when it is the first event seen naming its object;
- dense (``DIM`` numbers): how many values it holds, the shares of them that are keyable, numeric, words and prose, how
  many ids it holds, the log time since the last event naming the same object and since the last of its family (None:
  the first).

Field names are never read; the envelope's own ids (``id``, ``causedby``) are left out as the store leaves them out of
handles."""

from __future__ import annotations

import math

from ..projinfer.infer import NUM_RE, TIME_RE, keyable, numeric, token_like
from ..projinfer.flat import values

DIM = 8
NAMES = ["values", "keyable", "numeric", "words", "prose", "ids", "gap-object", "gap-family"]
SKIP = {"id", "causedby", "seq", "time"}
WORDS = 12                  # words kept an event at most
WORD_LEN = 32


def shape(x) -> str:
    if isinstance(x, bool):
        return "bool"
    if isinstance(x, int):
        return "int"
    if isinstance(x, float):
        return "float"
    s = str(x)
    if TIME_RE.match(s):
        return "time"
    if NUM_RE.match(s):
        return "num"
    if any(c.isspace() for c in s):
        return "text"
    if token_like(s):
        return "word"
    if keyable(s):
        return "id"
    return "other"


def is_id(x) -> bool:
    """A value that could name an object and is not a word or a small number."""
    if isinstance(x, bool) or not keyable(x):
        return False
    if isinstance(x, int) or (isinstance(x, str) and NUM_RE.match(x)):
        return len(str(x)) >= 4
    return not token_like(x) and len(str(x)) >= 3


def signature(row: dict, fam: str, gap_object: float | None, gap_family: float | None,
              names: dict | None = None) -> tuple[list[str], list[float]]:
    """The event's tokens and dense vector. ``names``: value -> the kinds of object whose ids it is (``o=`` tokens)."""
    toks = {"f=" + fam}
    shapes: dict = {}
    n = key = num = word = prose = ids = 0
    words = []
    kinds = set()
    for p, v in row.items():
        if p in SKIP:
            continue
        for x in values(v):
            n += 1
            sh = shape(x)
            shapes[sh] = shapes.get(sh, 0) + 1
            key += keyable(x)
            num += numeric(x)
            if isinstance(x, str):
                if sh == "word" and len(x) <= WORD_LEN and len(words) < WORDS:
                    words.append(x)
                elif sh == "text":
                    prose += 1
                if sh == "word":
                    word += 1
            if is_id(x):
                ids += 1
                if names:
                    kinds.update(names.get(str(x), ()))
    toks.update("w=" + w for w in words)
    toks.update(f"s={sh}:{int(math.log2(k)) if k else 0}" for sh, k in shapes.items())
    toks.update("o=" + k for k in kinds)
    if gap_object is None:
        toks.add("g=first")
    m = max(1, n)
    dense = [math.log1p(n), key / m, num / m, word / m, prose / m, math.log1p(ids),
             math.log1p(max(0.0, gap_object)) if gap_object is not None else None,
             math.log1p(max(0.0, gap_family)) if gap_family is not None else None]
    return sorted(toks), [None if x is None else round(x, 5) for x in dense]
