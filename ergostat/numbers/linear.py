"""Online linear classifiers whose mistakes are the training signal: the learning strategy of the modelling_perceptron
and modelling_passive_aggressive templates (docs/MODELLING_PERCEPTRON.md, docs/MODELLING_PASSIVE_AGGRESSIVE.md).

modelling2's validator is its expensive check: a candidate materialization's variants each compiled, folded over the sample
and scored on held-out time (``library/run/modelling2._validate_one``). Here a cheap linear model learns, from that
check's own verdicts, what it will say: each candidate a point ``x`` of features read from the candidate and from the
value profiles of its key's fields (``projinfer/profile.py``: how distinct, keyable, numeric, recurring, long-lived
they are), standardised by a running mean and variance; its label the validator's verdict (validated +1, rejected -1).
Every time the validator rules, the model is checked against it first (a *mistake* when its sign was wrong) and then
updated by its rule:

- **perceptron** (Rosenblatt; averaged, Freund and Schapire 1999): on a mistake ``w += y x``; the decision and the
  order read the *averaged* weights (the mean of ``w`` over every check), which settle where the plain ones never do on
  data that no line separates. With standardised features and weights from zero its decisions do not depend on a
  learning rate, so it has none: its knob is ``doubt``, the band of geometric margin (in standard deviations) inside
  which it calls itself unsure.
- **passive-aggressive** (Crammer et al. 2006, PA-I): with the hinge loss ``max(0, 1 - y w.x)``, ``w += tau y x``,
  ``tau = min(C, loss / |x|^2)``: passive while the point is right by a margin of 1, aggressive enough to correct it
  otherwise, never by more than ``C`` (the aggressiveness, a gain limit). It is unsure inside that margin (|w.x| < 1).

The model orders the candidates the expensive check takes next (the most doubtful first: the least margin), and rules
the confident rejections itself (a margin past the doubt band, once it is trusted: enough verdicts kept and its error
on them under the goal), sparing the check; a seeded share of those (``explore``) still goes to the check, so its
labels never come only from where it already agrees with itself. Its verdicts are kept (a bounded buffer: the
dataset), and the trainer passes over them in a seeded order while its error on them is over the goal (the epochs).
Deterministic given its seed. Standard library only."""

from __future__ import annotations

import math
import random

KINDS = ("perceptron", "pa")
BUFFER = 400                 # labelled verdicts kept (the oldest dropped)
TRUST = 12                   # verdicts it needs, both labels among them, before it rules on its own
CLIP = 5.0                   # a standardised feature held within this many standard deviations

FEATURES = ("events", "objects", "events_per_object", "object_share", "kinds", "states", "fields", "families",
            "key_arity", "links", "has_state", "variants", "classes", "sample_share",
            "key_distinct", "key_keyable", "key_numeric", "key_recurring", "key_lifetime", "key_length", "key_shaped",
            "key_known")


def features(x: dict, profs: dict | None = None, sample: int = 0, span: float | None = None) -> list[float]:
    """A candidate's raw features (``FEATURES``): its size and shape as drafted, and its key fields' value profiles
    (their mean over the key's fields; ``key_known`` 0 with no profile)."""
    ev = float(x.get("events") or 0)
    ob = float(x.get("items") or 0)
    keys = [k for k in (x.get("key") or []) if isinstance(k, str)]
    ps = [profs[k] for k in keys if profs and k in profs]
    f = [math.log1p(ev), math.log1p(ob), math.log1p(ev / max(1.0, ob)), ob / max(1.0, ev),
         float(len(x.get("kinds") or [])), float(len(x.get("states") or [])), float(len(x.get("fields") or [])),
         float(len(x.get("families") or [])), float(len(keys)), float(len(x.get("links") or [])),
         1.0 if x.get("state_path") else 0.0, float(len(set((x.get("variants") or {}).values()))),
         float(len(x.get("classes") or [])), ev / max(1.0, float(sample))]
    if ps:
        def mean(g):
            vs = [g(p) for p in ps]
            vs = [v for v in vs if v is not None]
            return sum(vs) / len(vs) if vs else 0.0
        wide = max(1e-9, (span[1] - span[0]) if span and span[0] is not None else 0.0)
        f += [mean(lambda p: p.distinct() / max(1, p.n)), mean(lambda p: p.keyable / max(1, p.n)),
              mean(lambda p: p.num / max(1, p.n)), mean(lambda p: p.recurring()),
              mean(lambda p: min(1.0, (p.lifetime() or 0.0) / wide) if wide > 1e-9 else 0.0),
              mean(lambda p: math.log1p(p.median_len())), mean(lambda p: 1.0 if p.shape_of() else 0.0), 1.0]
    else:
        f += [0.0] * 7 + [0.0]
    return [float(v) if math.isfinite(v) else 0.0 for v in f]


class Model:
    """One online linear classifier (``kind``: perceptron or pa) and its standardiser, its verdicts and its counts;
    ``dump``/``load`` as plain data (kept in the store's meta)."""

    def __init__(self, kind: str = "perceptron", d: int = len(FEATURES)):
        assert kind in KINDS
        self.kind, self.d = kind, d
        self.w = [0.0] * (d + 1)                 # (the last: the bias, its input 1)
        self.u = [0.0] * (d + 1)                 # (the averaged perceptron's running sum, c-weighted)
        self.c = 1                               # steps taken (the average's denominator)
        self.n = 0                               # standardiser: points seen, their means, their sums of squares
        self.mean = [0.0] * d
        self.m2 = [0.0] * d
        self.checks = self.mistakes = self.updates = self.capped = self.spared = self.explored = 0
        self.loss = 0.0
        self.recent: list[int] = []              # the last checks: 1 a mistake
        self.buffer: list[list] = []             # [raw features, label, id]
        self.draws = 0                           # (the seeded draws taken: the next one's place)
        self.seen: dict = {}                     # candidate -> its events when its point was last seen

    # ---- the standardiser

    def see(self, raw: list[float], ident: str | None = None, size=None) -> None:
        """One point into the running mean and variance (Welford); a candidate's once a size (``ident``, ``size``)."""
        if ident is not None:
            if self.seen.get(ident) == size:
                return
            self.seen[ident] = size
            if len(self.seen) > 4 * BUFFER:
                for k in list(self.seen)[:len(self.seen) - 4 * BUFFER]:
                    del self.seen[k]
        self.n += 1
        for i, v in enumerate(raw):
            dlt = v - self.mean[i]
            self.mean[i] += dlt / self.n
            self.m2[i] += dlt * (v - self.mean[i])

    def z(self, raw: list[float]) -> list[float]:
        out = []
        for i, v in enumerate(raw):
            sd = math.sqrt(self.m2[i] / (self.n - 1)) if self.n > 1 else 0.0
            out.append(max(-CLIP, min(CLIP, (v - self.mean[i]) / sd)) if sd > 1e-12 else 0.0)
        return out + [1.0]

    # ---- deciding

    def weights(self) -> list[float]:
        """The weights it decides with: the averaged ones for the perceptron, the online ones for PA."""
        if self.kind == "perceptron":
            return [w - u / self.c for w, u in zip(self.w, self.u)]
        return self.w

    def score(self, raw: list[float]) -> float:
        return sum(a * b for a, b in zip(self.weights(), self.z(raw)))

    def margin(self, raw: list[float]) -> float:
        """How sure it is, signed (over 0: it says validated): the perceptron's geometric margin (its score over its
        weights' norm, in standard deviations of the features), PA's functional one (its score, sure past 1)."""
        s = self.score(raw)
        if self.kind == "perceptron":
            nw = math.sqrt(sum(w * w for w in self.weights()))
            return s / nw if nw > 1e-12 else 0.0
        return s

    def trusted(self, goal: float) -> bool:
        """It rules on its own once it has ``TRUST`` verdicts of both labels and its error on them is at or under
        ``goal``."""
        ys = {b[1] for b in self.buffer}
        return len(self.buffer) >= TRUST and ys == {1, -1} and self.error() <= goal

    # ---- learning

    def step(self, z: list[float], y: int, C: float = 0.1) -> dict:
        """One update on one labelled point (already standardised): the perceptron's on a mistake, PA-I's on a loss."""
        s = sum(a * b for a, b in zip(self.w, z))
        mistake = y * s <= 0
        tau = 0.0
        if self.kind == "perceptron":
            if mistake:
                tau = 1.0
        else:
            loss = max(0.0, 1.0 - y * s)
            if loss > 0:
                n2 = sum(v * v for v in z)
                tau = min(C, loss / n2) if n2 > 0 else 0.0
                if n2 > 0 and loss / n2 > C:
                    self.capped += 1             # (the step cut to C: saturated)
        if tau:
            for i, v in enumerate(z):
                self.w[i] += tau * y * v
                self.u[i] += self.c * tau * y * v
            self.updates += 1
        self.c += 1
        return {"mistake": mistake, "tau": round(tau, 6), "loss": max(0.0, 1.0 - y * s)}

    def learn(self, raw: list[float], y: int, ident: str = "", C: float = 0.1) -> dict:
        """The expensive check ruled ``y`` on a point: it is checked against the model first (a mistake when the sign
        it decides with was wrong), then the model updated, and the verdict kept."""
        said = self.margin(raw)
        mistake = (said > 0) != (y > 0) or said == 0
        self.checks += 1
        self.mistakes += int(mistake)
        self.recent = (self.recent + [int(mistake)])[-50:]
        got = self.step(self.z(raw), y, C)
        self.loss += got["loss"]                 # (the hinge loss of each live check: PA's sensor)
        self.buffer = [b for b in self.buffer if not ident or b[2] != ident][-(BUFFER - 1):] + [[raw, y, ident]]
        return {"margin": round(said, 4), "mistake": mistake, "tau": got["tau"]}

    def epoch(self, seed: int, C: float = 0.1) -> int:
        """One pass over the kept verdicts in a seeded order (the trainer's): the mistakes it made."""
        order = list(range(len(self.buffer)))
        random.Random(f"{seed}:{self.c}").shuffle(order)
        wrong = 0
        for i in order:
            raw, y, _ = self.buffer[i]
            wrong += int(self.step(self.z(raw), y, C)["mistake"])
        return wrong

    def error(self) -> float:
        """The share of the kept verdicts it decides wrong now (the auxiliary its goal holds)."""
        return self.wrong() / len(self.buffer) if self.buffer else 0.0

    def wrong(self) -> int:
        return sum(1 for raw, y, _ in self.buffer if (self.margin(raw) > 0) != (y > 0))

    def draw(self, seed: int) -> float:
        """The next seeded draw in [0, 1) (whether a confident one still goes to the check)."""
        self.draws += 1
        return random.Random(f"{seed}:draw:{self.draws}").random()

    # ---- kept

    def dump(self) -> dict:
        return {k: getattr(self, k) for k in ("kind", "d", "w", "u", "c", "n", "mean", "m2", "checks", "mistakes",
                                              "updates", "capped", "spared", "explored", "loss", "recent", "buffer",
                                              "draws", "seen")}

    @classmethod
    def load(cls, x: dict | None, kind: str) -> "Model":
        m = cls(kind)
        if x and x.get("kind") == kind and x.get("d") == m.d:
            for k, v in x.items():
                setattr(m, k, v)
        return m


def doubtful(m: Model, margin: float, band: float) -> bool:
    """Whether a point is inside the doubt band (perceptron: ``band`` standard deviations of margin; PA: its margin of
    1, the hinge loss's)."""
    return abs(margin) < (band if m.kind == "perceptron" else 1.0)


def order(items: list, margins: dict, seed: int) -> list:
    """The candidates in the order the expensive check takes them: the most doubtful (least margin) first, ties in a
    seeded order."""
    def tie(x):
        return random.Random(f"{seed}:{x['id']}").random()
    return sorted(items, key=lambda x: (abs(margins[x["id"]]), tie(x)))
