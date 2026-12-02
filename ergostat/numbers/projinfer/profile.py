"""A field's value profile: what its values are, learned from the values only (never from the field's name), kept
incrementally and mergeable, so that a fold adds a batch of events to it and never reads the record again.

A field is an opaque path (``data.f3a91c2``); its profile holds:

- **a value sketch** (KMV: the ``K`` values of smallest hash, each with its first and last time and how many times it
  was seen). Every field hashes alike, so two fields' sketches are a coordinated sample of their values: how much of
  one's value set is the other's (containment), and *when* their shared values appear in each, are read from the two
  sketches without the values themselves. The sketch is exact while the field has fewer than ``K`` values.
- **a distinct count** (from the sketch: the ``K``-th smallest hash says how many values there are).
- **its shape**: how many values are numbers, integers, keyable (could name an object), word-like; their lengths;
  their character classes and their commonest shapes (``ff-4012`` is ``a-9``).
- **its behaviour over time**, from the sketch's values: how long a value lives (first to last seen, against the
  field's span) and how many of them recur.

Standard library only."""

from __future__ import annotations

import hashlib
import json
import re

K = 256                    # values kept in a sketch
SHAPES = 8                 # commonest shapes kept
TOP = 2 ** 64
NUM_RE = re.compile(r"^-?\d+(\.\d+)?$")


def h64(s: str) -> int:
    return int.from_bytes(hashlib.blake2b(s.encode(), digest_size=8).digest(), "big")


def text(v) -> str:
    """A value as the sketch hashes it: its text (the number 5 and the text "5" are one value)."""
    if isinstance(v, bool):
        return str(v).lower()
    return str(v)[:100]


def shape(v: str) -> str:
    """A value's shape: its letters a, its digits 9, runs collapsed (ff-4012 and ff-17 are both a-9)."""
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[0-9]", "9", re.sub(r"[A-Za-z]", "a", v)))


class Profile:
    """One field's profile (module docstring). ``add`` a value at a time; ``merge`` another; ``dump``/``load`` JSON."""

    __slots__ = ("n", "num", "ints", "keyable", "words", "lsum", "lmin", "lmax", "shapes", "kmv", "top", "first",
                 "last")

    def __init__(self):
        self.n = self.num = self.ints = self.keyable = self.words = self.lsum = 0
        self.lmin, self.lmax = 10 ** 9, 0
        self.shapes: dict[str, int] = {}
        self.kmv: dict[int, list] = {}          # hash -> [first, last, count]
        self.top = TOP                          # the largest hash kept once the sketch is full
        self.first = self.last = None

    # ---- adding

    def add(self, v, t: float, hv: int | None = None, keyable: bool | None = None, word: bool | None = None) -> None:
        s = text(v)
        self.n += 1
        L = len(s)
        self.lsum += L
        self.lmin = min(self.lmin, L)
        self.lmax = max(self.lmax, L)
        isnum = (isinstance(v, (int, float)) and not isinstance(v, bool)) or bool(NUM_RE.match(s))
        if isnum:
            self.num += 1
            if "." not in s:
                self.ints += 1
        if keyable:
            self.keyable += 1
        if word:
            self.words += 1
        sh = shape(s)
        if sh in self.shapes:
            self.shapes[sh] += 1
        elif len(self.shapes) < SHAPES:
            self.shapes[sh] = 1
        else:
            self.shapes["*"] = self.shapes.get("*", 0) + 1
        self.first = t if self.first is None else min(self.first, t)
        self.last = t if self.last is None else max(self.last, t)
        h = h64(s) if hv is None else hv
        e = self.kmv.get(h)
        if e is not None:
            e[0], e[1], e[2] = min(e[0], t), max(e[1], t), e[2] + 1
        elif len(self.kmv) < K:
            self.kmv[h] = [t, t, 1]
            if len(self.kmv) == K:
                self.top = max(self.kmv)
        elif h < self.top:
            del self.kmv[self.top]
            self.kmv[h] = [t, t, 1]
            self.top = max(self.kmv)

    def merge(self, o: "Profile") -> "Profile":
        self.n += o.n
        self.num += o.num
        self.ints += o.ints
        self.keyable += o.keyable
        self.words += o.words
        self.lsum += o.lsum
        self.lmin, self.lmax = min(self.lmin, o.lmin), max(self.lmax, o.lmax)
        for k, c in o.shapes.items():
            if k in self.shapes or len(self.shapes) < SHAPES:
                self.shapes[k] = self.shapes.get(k, 0) + c
            else:
                self.shapes["*"] = self.shapes.get("*", 0) + c
        for h, (a, b, c) in o.kmv.items():
            e = self.kmv.get(h)
            if e is not None:
                e[0], e[1], e[2] = min(e[0], a), max(e[1], b), e[2] + c
            else:
                self.kmv[h] = [a, b, c]
        if len(self.kmv) > K:
            for h in sorted(self.kmv)[K:]:
                del self.kmv[h]
        self.top = max(self.kmv) if len(self.kmv) >= K else TOP
        if o.first is not None:
            self.first = o.first if self.first is None else min(self.first, o.first)
            self.last = o.last if self.last is None else max(self.last, o.last)
        return self

    # ---- reading

    def distinct(self) -> float:
        """Its distinct values: exact under ``K``, else estimated from the ``K``-th smallest hash."""
        if len(self.kmv) < K:
            return float(len(self.kmv))
        return (K - 1) / (self.top / TOP)

    def kind(self) -> str | None:
        """``num`` (integers), ``str`` (keyable text) or None (neither: floats, prose, a mix)."""
        if not self.n or self.keyable < 0.9 * self.n:
            return None
        if self.ints >= 0.9 * self.n:
            return "num"
        if self.num <= 0.1 * self.n:
            return "str"
        return None

    def median_len(self) -> float:
        return self.lsum / max(1, self.n)

    def lifetime(self) -> float | None:
        """The median share of the field's span a recurring value lives (first to last seen); None when none
        recurs."""
        span = (self.last or 0) - (self.first or 0)
        if span <= 0:
            return None
        lives = sorted((b - a) / span for a, b, c in self.kmv.values() if c >= 2)
        return lives[len(lives) // 2] if lives else None

    def recurring(self) -> float:
        """The share of its (sketched) values seen twice or more."""
        return sum(1 for e in self.kmv.values() if e[2] >= 2) / max(1, len(self.kmv))

    def shape_of(self) -> str | None:
        """Its commonest shape, when it holds most of its values."""
        if not self.shapes:
            return None
        s, c = max(self.shapes.items(), key=lambda kv: (kv[1], kv[0]))
        return s if s != "*" and c >= 0.5 * self.n else None

    def summary(self) -> dict:
        lt = self.lifetime()
        return {"values": self.n, "distinct": round(self.distinct()), "kind": self.kind(),
                "numeric": round(self.num / max(1, self.n), 4), "length": [self.lmin if self.n else 0, self.lmax],
                "shape": self.shape_of(), "lifetime": None if lt is None else round(lt, 4),
                "recurring": round(self.recurring(), 4)}

    # ---- storing

    def dump(self) -> str:
        return json.dumps([self.n, self.num, self.ints, self.keyable, self.words, self.lsum, self.lmin, self.lmax,
                           self.shapes, self.first, self.last,
                           [[format(h, "x"), a, b, c] for h, (a, b, c) in self.kmv.items()]], separators=(",", ":"))

    @classmethod
    def load(cls, s: str) -> "Profile":
        p = cls()
        (p.n, p.num, p.ints, p.keyable, p.words, p.lsum, p.lmin, p.lmax, p.shapes, p.first, p.last, kmv) = json.loads(s)
        p.kmv = {int(h, 16): [a, b, c] for h, a, b, c in kmv}
        p.top = max(p.kmv) if len(p.kmv) >= K else TOP
        return p


class Profiler:
    """Profiles of many fields at once, from flattened events (``flat.flatten``): one per path, with a value's hash
    computed once a batch. The universe (every keyable value of a kind, in any field) is kept as two more profiles,
    ``UNIVERSE[kind]``: the chance tests read how many values there are to draw from."""

    UNIVERSE = {"num": "\x00num", "str": "\x00str"}

    def __init__(self):
        self.p: dict[str, Profile] = {}
        self._h: dict[str, int] = {}

    def add_row(self, row: dict, t: float, skip=("source", "type", "id")) -> None:
        from .flat import values
        from .infer import keyable, token_like
        for path, v in row.items():
            if path in skip:
                continue
            f = self.p.get(path)
            if f is None:
                f = self.p[path] = Profile()
            for x in values(v):
                s = text(x)
                h = self._h.get(s)
                if h is None:
                    if len(self._h) > 200_000:
                        self._h.clear()
                    h = self._h[s] = h64(s)
                k = keyable(x)
                f.add(x, t, h, k, token_like(x))
                if k:
                    u = self.UNIVERSE["num" if NUM_RE.match(s) and "." not in s else "str"]
                    g = self.p.get(u)
                    if g is None:
                        g = self.p[u] = Profile()
                    g.add(x, t, h, True)


def build(rows: list[dict], times: list[float]) -> dict[str, Profile]:
    """The rows' profiles, one per path (and the universe's)."""
    pr = Profiler()
    for r, t in zip(rows, times):
        pr.add_row(r, t)
    return pr.p
