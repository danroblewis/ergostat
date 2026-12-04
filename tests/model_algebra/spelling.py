"""The two spellings of a model query: today's (ergostat/modelquery at bdc68adb8) and the model algebra's
(docs/proposals/model-algebra.md, revision 4, section 20.1).

- ``rewrite(old)`` is the migration (sections 7.5 and 16): a saved query in today's words to the new words. These are
  the rewrite script's rules, one per row of the doc's tables, each named, so a saved query says which rules it used.
- ``downgrade(new)`` is the other way, for the adapter that runs the corpus against today's engine: a query in the new
  words to today's, or ``Unsupported`` when today's language has no form for it (a group, a sub-query, a time step, a
  fork, a bare slice ...). It is a test aid, not part of the language.

Both work on the text, step by step (a step is the text between top-level pipes). Neither is a parser: they handle the
forms the corpus and the saved queries use, and say ``Unsupported`` (downgrade) or leave a step alone (rewrite) for the
rest."""

from __future__ import annotations

import re

KIND_NOUN = {"goal": "goals", "block": "blocks", "stock": "stocks", "flow": "flows", "sensor": "sensors",
             "valve": "valves", "controller": "controllers", "auxiliary": "auxiliaries", "parameter": "parameters",
             "projection": "projections", "system": "systems", "budget": "budgets", "daemon": "daemons"}
NOUN_KIND = {v: k for k, v in KIND_NOUN.items()}
SINGULAR = ("goal", "projection", "block", "item", "loop", "budget", "system")
STATES = ("met", "correcting", "stuck", "unmeasured")               # a goal's state words (7.3)
RUNGS = ("person", "ai", "narrow-ai", "decision", "program", "rule")  # a block's rung words
READINGS = ("internal", "inferred", "failing", "daemon", "alarm", "quiet", "ran", "drawn")   # yes-or-no readings
TIME_WORDS = ("during", "since", "between")
NEW_ONLY = ("unexplained", "shared", "overlap", "against", "feedback", "count")
# today's converting (expand) steps: what follows one of them is rows, not parts (parse.py EXPAND)
EXPAND = ("states", "stays", "fields", "items", "moves", "kinds", "runs", "sessions", "events", "definition", "inbox",
          "steps", "funnel", "loops", "follow", "field", "attention", "refused", "spans", "relations", "parts",
          "decisions", "crossings", "alarms", "compare", "placed", "proposals", "numbers", "buckets", "counted",
          "costs", "with", "assist", "questions", "made", "compared", "next", "lineage", "writers", "readers",
          "causes", "caused", "neighbours", "associations", "feedback")
DRAWINGS = ("dynamics", "control", "process", "blocks", "diagram")
SELECTING = ("connecting", "path", "around", "goal", "loop", "item", "about", "projection", "budget", "keep", "drop")


class Unsupported(Exception):
    """A query in the new words that today's language cannot say."""


def split(text: str) -> list[str]:
    """The steps of a query: the text between pipes outside brackets and quotes, each stripped, comments dropped."""
    text = "\n".join(line.split("#", 1)[0] if "'" not in line.split("#", 1)[0] else line
                     for line in text.splitlines())
    out, depth, cur, quote = [], 0, [], None
    for ch in text:
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "'\"":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "|" and depth == 0:
            out.append(" ".join("".join(cur).split()))
            cur = []
            continue
        cur.append(ch)
    out.append(" ".join("".join(cur).split()))
    return out


def join(steps: list[str]) -> str:
    return " | ".join(steps)


def _word(step: str) -> str:
    return step.split(" ", 1)[0] if step else ""


# ---------------------------------------------------------------- the migration: today's words to the new ones
_AND = re.compile(r"\s+and\s+")


def _conjuncts(cond: str) -> list[str] | None:
    """A condition's ``and``-joined parts, or None when it has ``or``, brackets or quotes holding ``and``."""
    if re.search(r"\bor\b", cond) or "(" in cond.replace("in (", "") or "'" in cond and " and " in cond.split("'")[1]:
        return None
    return [c.strip() for c in _AND.split(cond)]


def _quality(c: str, kind: str) -> str | None:
    """One conjunct as a quality word after the noun (7.3), or None when it is not one."""
    m = re.fullmatch(r"(not\s+)?([\w-]+)", c)
    if m and m[2] in READINGS:
        return f"{'not ' if m[1] else ''}{m[2]}"
    m = re.fullmatch(r"(state|rung)\s*(=|!=)\s*([\w-]+)", c)
    if m and (m[3] in STATES if m[1] == "state" else m[3] in RUNGS):
        return f"{'not ' if m[2] == '!=' else ''}{m[3]}"
    m = re.fullmatch(r"(state|rung)\s+in\s+\(([^)]*)\)", c)
    if m:
        vals = [v.strip() for v in m[2].split(",")]
        if all(v in (STATES if m[1] == "state" else RUNGS) for v in vals):
            return ", ".join(vals)
    m = re.fullmatch(r"scope\s*=\s*(\$?[\w.-]+)", c)
    if m:
        return f"in {m[1]}"
    return None


def _rewrite_where(step: str, after: list[str], used: list[str]) -> list[str]:
    """``where kind = X ...`` on parts as a noun with its qualities, any rest a ``where``; or a singular for a name."""
    cond = step[len("where "):].strip()
    parts = _conjuncts(cond)
    if parts is None:
        return [step]
    kinds = None
    for c in parts:
        m = re.fullmatch(r"kind\s*=\s*([\w-]+)", c) or re.fullmatch(r"kind\s+in\s+\(([^)]*)\)", c)
        if m:
            got = [k.strip() for k in m[1].split(",")]
            if all(k in KIND_NOUN for k in got):
                kinds = (c, got)
            break
    if kinds is None:
        m = re.fullmatch(r"id\s*=\s*(\$[\w.-]+)", cond)
        if m:
            used.append("where id = $V -> keep $V")
            return [f"keep {m[1]}"]
        m = re.fullmatch(r"in\s*=?\s*(\$?[\w.-]+)", cond)
        if m:
            used.append("where in S -> system S")
            return [f"system {m[1]}"]
        return [step]
    rest = [c for c in parts if c != kinds[0]]
    named = [c for c in rest if re.fullmatch(r"name\s*=\s*\S+", c)]
    if named and len(kinds[1]) == 1:
        name = named[0].split("=", 1)[1].strip().strip("'\"")
        k = kinds[1][0]
        others = [c for c in rest if c not in named]
        if k in SINGULAR:
            used.append("where kind = X and name = V -> X V (the singular, its focus)")
            return [f"{k} {name}"] + ([f"where {' and '.join(others)}"] if others else [])
        if not name.startswith("$"):
            used.append("where kind = X and name = V -> keep X.V")
            return [f"keep {k}.{name}"] + ([f"where {' and '.join(others)}"] if others else [])
        return [step]
    quals, left = [], []
    for c in rest:
        q = _quality(c, kinds[1][0])
        (quals if q is not None else left).append(q if q is not None else c)
    noun = ", ".join(KIND_NOUN[k] for k in kinds[1])
    used.append("where kind = X -> the plural noun" + (" and its qualities" if quals else "")
                + (" (the rest a where)" if left else ""))
    return [" ".join([noun, *quals])] + ([f"where {' and '.join(left)}"] if left else [])


def rewrite(old: str) -> tuple[str, list[str]]:
    """A saved query in today's words, in the new words; and the names of the rules that changed it."""
    steps = split(old)
    used: list[str] = []
    out = [steps[0]]
    rows = False                                   # past a converting step: a where there is on rows, unchanged
    for i, s in enumerate(steps[1:], 1):
        w = _word(s)
        after = steps[i + 1:]
        if not rows and w == "where":
            out += _rewrite_where(s, after, used)
            continue
        if not rows and s == "drop where internal":
            used.append("drop where internal -> drop internal")
            out.append("drop internal")
            continue
        if not rows and w == "drop" and s.startswith("drop where "):
            got = _rewrite_where(s[len("drop "):], after, [])
            if len(got) == 1 and not got[0].startswith(("where", "keep", "system")) and _word(got[0]) not in SINGULAR:
                used.append("drop where kind = X -> drop X")
                out.append(f"drop {got[0]}")
                continue
        if w == "loops" and not rows:
            nxt = after[0] if after else ""
            if _word(nxt) in SELECTING or nxt.startswith("as ") and nxt.split()[1] in DRAWINGS:
                prev = out[-1]
                if prev.startswith("keep "):
                    used.append("keep X | loops (before a drawing) -> loops through X")
                    out[-1] = f"loops through {prev[5:]}"
                else:
                    used.append("Q | loops (before a drawing) -> loops through (Q)")
                    out = [out[0], f"loops through ({join(out)})"]
                continue
            used.append("loops (a listing) -> feedback")
            out.append("feedback")
            rows = True
            continue
        if w in EXPAND:
            rows = True
        out.append(s)
    return join(out), used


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
