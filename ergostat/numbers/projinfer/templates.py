"""Ids inside strings: template mining (the Drain algorithm, streaming), so that ``"Job 4f2a1c started on w-3"`` gives
the job and the worker as fields of their own.

For each string field (an opaque path; never decided by its name), the miner learns **templates** from its values as
they are folded, Drain's way: a value is split into whitespace tokens (a token with a digit in it taken for a
parameter at once), grouped by its number of tokens and its first token, and joined to the template of its group it is
most like (the share of its tokens equal to the template's constant tokens, ``SIM`` or more), the template's tokens it
differs in becoming parameters (``<*>``); else it starts a template of its own. A field is **message-like**, and gives
derived fields, when its values say so: ``JUDGE`` values or more, nine in ten of them of ``TOKENS`` tokens, many
distinct values (``SPREAD``), sharing few templates (``SHARED``: five values or more to a template), and at least one
template with a parameter. A field whose values make more than ``CLUSTERS`` templates is free text: its mining stops
(prose has no template).

The **derived fields** of a message-like field ``F`` (``derive``), each then profiled, keyed and joined like any field:

- ``F~tpl``: the template the value is of (``t3``): a low-cardinality field, a discriminator of the event's kind;
- ``F~tplK.J``: the value's token ``J`` (from 0) where template ``K`` has a parameter, its punctuation stripped
  (``STRIP``): the id inside the message.

Each can be said in the materialization language without a new function (``expr``, ``when``): a token is
``F.split()[J].strip(...)``, a template ``F.split()[0] == 'Job' and F.split()[2] == 'started' and ...`` with its length.

Bounded: ``FIELDS`` fields mined, ``CLUSTERS`` templates a field, ``DISTINCT`` distinct values counted a field (by a
crc32: deterministic, never Python's ``hash``). The miner is a plain dict (``dump``/``load``), kept in the store's meta
between folds. Standard library only."""

from __future__ import annotations

import re
import zlib

SIM = 0.4                  # Drain's similarity: the share of a value's tokens equal to a template's constant tokens
TOKENS = (3, 40)           # a message's tokens, at least and at most
CLUSTERS = 50              # templates a field at most; past it, free text: its mining stops
FIELDS = 64                # fields mined at most
JUDGE = 50                 # values a field needs before it is judged message-like
DISTINCT = 256             # distinct values counted a field (past it: many)
SPREAD = 0.2               # a message-like field's distinct values: at least this share of its values (or DISTINCT)
SHARED = 5                 # ... and at least this many distinct values to a template
WILD = "<*>"
STRIP = ",;:.()[]{}<>"     # a token's punctuation, stripped from a parameter's value
SKIP = {"id", "type", "source", "item", "causedby", "seq", "time"}
DIGIT = re.compile(r"\d")


def toks(s: str) -> list[str]:
    return s.split()


class Miner:
    """The templates of each string field, learned one value at a time (``add``) and read (``derive``)."""

    def __init__(self, state: dict | None = None):
        self.f: dict = (state or {}).get("fields") or {}     # path -> its state (below)

    def dump(self) -> dict:
        return {"fields": self.f}

    @staticmethod
    def load(state: dict | None) -> "Miner":
        return Miner(state)

    # ---- learning

    def _field(self, path: str) -> dict | None:
        f = self.f.get(path)
        if f is None:
            if len(self.f) >= FIELDS:
                return None
            # n values, msg of TOKENS tokens, seen: crc32 of distinct values (DISTINCT at most), many: more seen,
            # free: too many templates, next: the next template's number, tpl: [[number, tokens, count]]
            f = self.f[path] = {"n": 0, "msg": 0, "seen": [], "many": 0, "free": 0, "next": 1, "tpl": []}
        return f

    def add(self, path: str, v: str) -> None:
        """One value of the field folded in: its template learned or made more general."""
        f = self._field(path)
        if f is None or f["free"]:
            return
        f["n"] += 1
        t = toks(v)
        if not TOKENS[0] <= len(t) <= TOKENS[1]:
            return
        f["msg"] += 1
        if not f["many"]:
            h = zlib.crc32(v.encode())
            if h not in f["seen"]:
                if len(f["seen"]) < DISTINCT:
                    f["seen"].append(h)
                else:
                    f["many"] = 1
                    f["seen"] = []
        seq = [WILD if DIGIT.search(x) else x for x in t]
        best, bs = None, -1.0
        for c in f["tpl"]:
            if len(c[1]) != len(seq) or not _head(c[1], seq):
                continue
            s = _sim(c[1], seq)
            if s > bs + 1e-12:
                best, bs = c, s
        if best is not None and bs >= SIM:
            best[1] = [a if a == b else WILD for a, b in zip(best[1], seq)]
            best[2] += 1
            return
        if len(f["tpl"]) >= CLUSTERS:
            f["free"], f["tpl"], f["seen"] = 1, [], []
            return
        f["tpl"].append([f["next"], seq, 1])
        f["next"] += 1

    def add_row(self, row: dict) -> None:
        """Each string field of the row: mined from its first value of several words on (its every value counted)."""
        for p, v in row.items():
            if isinstance(v, str) and (p in self.f or (p not in SKIP and "[" not in p and "~" not in p
                                                       and " " in v.strip())):
                self.add(p, v)

    # ---- reading

    def judged(self) -> list[str]:
        """The message-like fields' paths."""
        out = []
        for p, f in self.f.items():
            if f["free"] or f["n"] < JUDGE or f["msg"] < 0.9 * f["n"] or not f["tpl"]:
                continue
            distinct = DISTINCT if f["many"] else len(f["seen"])
            if distinct < SPREAD * f["msg"] and not f["many"]:
                continue
            if distinct < SHARED * len(f["tpl"]):
                continue
            if not any(WILD in c[1] for c in f["tpl"]):
                continue
            out.append(p)
        return out

    def messages(self) -> dict:
        """The message-like fields: path -> {template number: tokens}."""
        return {p: {c[0]: list(c[1]) for c in self.f[p]["tpl"]} for p in self.judged()}

    def live(self) -> dict:
        """The message-like fields' templates as they are (``derive`` reads them)."""
        return {p: {c[0]: c[1] for c in self.f[p]["tpl"]} for p in self.judged()}

    def derive(self, row: dict, msgs: dict | None = None) -> dict:
        return derive(row, self.messages() if msgs is None else msgs)


def derive(row: dict, msgs: dict) -> dict:
    """The row with its message-like fields' derived fields added (``F~tpl``, ``F~tplK.J``): the template a value
    is of is the one whose constant tokens it has, all of them (the most of them, then the oldest)."""
    if not msgs:
        return row
    add = {}
    for p, tpls in msgs.items():
        v = row.get(p)
        if not isinstance(v, str):
            continue
        t = toks(v)
        k = match(tpls, t)
        if k is None:
            continue
        add[f"{p}~tpl"] = f"t{k}"
        for j, x in enumerate(tpls[k]):
            if x == WILD:
                y = t[j].strip(STRIP)
                if y:
                    add[f"{p}~tpl{k}.{j}"] = y
    if add:
        row = {**row, **add}
    return row


def _head(tpl: list, seq: list) -> bool:
    """Drain's tree: a value is compared with the templates of its first token (a parameter's: any)."""
    return tpl[0] == seq[0] or tpl[0] == WILD or seq[0] == WILD


def _sim(tpl: list, seq: list) -> float:
    return sum(1 for a, b in zip(tpl, seq) if a != WILD and a == b) / len(seq)


def match(tpls: dict, t: list) -> int | None:
    """The template (its number) whose every constant token the tokens ``t`` have, of the same length: of several,
    the one of most constant tokens, then the oldest."""
    best, bn = None, -1
    for k in sorted(tpls):
        c = tpls[k]
        if len(c) != len(t) or any(a != WILD and a != b for a, b in zip(c, t)):
            continue
        n = sum(1 for a in c if a != WILD)
        if n > bn:
            best, bn = k, n
    return best


# ---- the derived fields' paths, and what reads them in the materialization language

TPL = re.compile(r"^(.*)~tpl(\d+)\.(\d+)$")
ACTIVE: dict = {}          # the message-like fields of the search running (Miner.messages()): path -> {number: tokens}


def slot(path: str) -> tuple[str, int, int] | None:
    """``F~tplK.J`` as (F, K, J); None for any other path."""
    m = TPL.match(path)
    return (m.group(1), int(m.group(2)), int(m.group(3))) if m else None


def is_template(path: str) -> bool:
    return path.endswith("~tpl")


def expr(base: str, j: int) -> str:
    """The expression of token ``j`` of the field read by ``base`` (an expression), its punctuation stripped."""
    return f"{base}.split()[{j}].strip({STRIP!r})"


def when(base: str, tokens: list) -> list[str]:
    """The conditions a value of the field read by ``base`` meets when it is of the template ``tokens``: each
    constant token in its place, and its length."""
    n = len(tokens)
    out = [f"{base}.split()[{j}] == {x!r}" for j, x in enumerate(tokens) if x != WILD]
    out.append(f"{base}.split()[{n - 1}] != null")
    out.append(f"{base}.split()[{n}] == null")
    return out


def words(path: str, k: int | None = None, j: int | None = None) -> str | None:
    """A label for what was found (never a decision): a template's constant words, or the word before a token."""
    f, kk, jj = (slot(path) or (path[:-4] if is_template(path) else None, k, j))
    if f is None or kk is None:
        return None
    t = (ACTIVE.get(f) or {}).get(kk)
    if not t:
        return None
    if jj is None:
        ws = [x for x in t if x != WILD and x.strip(STRIP).isalpha()]
        return "-".join(x.strip(STRIP).lower() for x in ws[:3]) or None
    for x in reversed(t[:jj]):
        if x != WILD and x.strip(STRIP).isalpha():
            return x.strip(STRIP).lower()
    return None
