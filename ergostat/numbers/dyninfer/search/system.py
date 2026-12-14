"""One current system, and what a change set makes of it (docs/proposals/joint-structure-search.md section 2).

A **system** is a change set against the base (``Changes``): the materializations the search started from (modelling2's, the
owner's), its materialization changes applied to them, the layers above built on the result by stage 1 (``materialise``:
stocks and flows, loops and cascades, each flow's drivers and each loop's orientation, as ``dyninfer.infer`` builds
them), then its dynamics changes applied in order. So a materialization change carries what depends on it (the stocks of the
new materialization, its flows, the loops on them: the compound moves of section 7 by construction), and a population holds
candidates as change sets, never as copies.

**The score** is the joint score (``bits.Scorer``) on held-out time *inside the training record*: the search reads
only the events up to the cut it was given, and holds out their newest ``HOLD_OUT`` (never the time a caller scores it
on). The materialization layer's bits are the materialization judge's (``materializations.Judge``). One scorer for every system: the
grid, the cut and the families are the record's (a rebuilt structure of the same events is scored by the same
scorer), so its cache of each part's bits by signature makes every delta a re-score of the change's cone.

Bounded: a materialised materialization set is cached by its signature (``MATERIALISED`` at most), each scored system's
parts by their signatures in the scorer's cache."""

from __future__ import annotations

from .. import bits as bt
from .. import laws
from .. import loops as lps
from .. import structure
from ..record import Record
from . import materializations as pj

HOLD_OUT = 0.3           # the newest share of the training record's span the search holds out to judge its moves
MATERIALISED = 48        # materialization sets kept built
BUILD = 100              # a materialization set's layers built cost this many units of work, a system scored one. A build's
                         # time varies with the record far more than with its size (aws-sim's 2,450 training events
                         # build in 2.7 s, a dyn case's 4,370 in 0.5 s, autoscale's 4,600 in 3 s): counted, not timed,
                         # a pass is the same on any machine; a build is some hundred scores on the dyn cases


class Context:
    """The events, the base materializations, the judge and the scorer one search shares."""

    def __init__(self, events: list[dict], materializations: list[dict], cut: float | None = None,
                 hold_out: float = HOLD_OUT, declared=(), b_loop: float | None = None, learn_to=False, apart=()):
        """``learn_to`` (a time, or None for all of it): not a search's context but the final one: every event
        observed, everything learnt up to ``learn_to`` (as ``dyninfer.infer`` does with its ``cut``). ``apart``:
        families (``source/type``) known not to be objects' events (modelling2 turned them away as readings or
        records): never taken by a materialization the search adds (``proposers.records``)."""
        evs = sorted(events, key=lambda e: float(e["time"]))
        if learn_to is not False:
            self.cut = float(evs[-1]["time"]) if evs else 0.0
            self.train = evs
            self.inner = learn_to
        else:
            self.cut = float(evs[-1]["time"]) if cut is None and evs else float(cut or 0.0)
            self.train = [e for e in evs if float(e["time"]) <= self.cut]
            t0 = float(self.train[0]["time"]) if self.train else 0.0
            self.inner = t0 + (1.0 - hold_out) * (self.cut - t0)
        self.ev = pj.Events(self.train)
        ids = set(self.ev.ids)
        self.base = [{"name": str(p["name"]), "members": {e: o for e, o in (p.get("members") or {}).items() if e in ids},
                      **({"declared": True} if p.get("declared") or str(p["name"]) in set(declared) else {}),
                      "_sig": str(len(p.get("members") or {}))}
                     for p in materializations]
        # (each event's kind as the model's materializations fold it: a family they take as several kinds is read as those
        # kinds, dyninfer's ``record.kinds_of``, the watch stream's ReplicaSets apart from its pods: kept by event
        # whichever materialization a move makes, or the controller that kind of record is would be lost to the search)
        self.kinds: dict = {}
        for p in materializations:
            for e, k in (p.get("kinds") or {}).items():
                if e in ids and k:
                    self.kinds.setdefault(e, (str(p["name"]), k))
        self.declared = {p["name"] for p in self.base if p.get("declared")}
        self.judge = pj.Judge(self.ev, self.base)
        self.prof = pj.Profiles(self.ev)
        self.apart = frozenset(apart)
        self.proto = pj.Prototypes(self.prof, self.base, self.ev)
        rec0 = Record(self.train, self.with_kinds(self.base), self.inner)
        self.step = bt.step_for(rec0)
        self.scorer = bt.Scorer(rec0, self.step, b_loop=bt.B_LOOP if b_loop is None else b_loop)
        self._built: dict = {}
        self._memo: dict = {}                 # (what every build of these events shares: structure.gauged's)
        self._series: dict | None = None
        self.stats = {"materialised": 0, "scored": 0, "work": 0.0}

    # --- materializations

    def materializations(self, changes: list) -> list[dict]:
        projs = [dict(p) for p in self.base]
        for c in changes:
            if c.layer == "materializations":
                got = c.apply_materializations(projs, self)
                if got is not None:
                    projs = got
        return projs

    def materialise(self, projs: list[dict]) -> dict:
        """Stage 1's layers on these materializations (cached): stocks, flows, readings, loops, drivers, orientation."""
        sig = pj.signature(projs)
        got = self._built.get(sig)
        if got is None:
            got = build(self.train, self.with_kinds([{"name": p["name"], "members": pj.members(p, self.ev)}
                                                     for p in projs]), self.inner, self.step, self._memo)
            got["materialization_bits"] = self.judge.bits(projs)
            # (dormant on the whole training record, not only on what the search learns from: a backlog that filled
            # once is dormant whichever side of the search's hold-out its one filling fell)
            rec = got["record"]
            inner, rec.cut = rec.cut, self.cut
            try:
                structure.dormant(got["stocks"], rec)
            finally:
                rec.cut = inner
            if self._series is None:
                self._series = dict(got["readings"])
            for n, r in self._series.items():
                # (the record's numbers are coded whatever the materializations: a reading's family a materialization takes
                # keeps its numbers coded as a series, by persistence, or a materialization of readings would drop them
                # from the code and look cheaper for it)
                if n not in got["readings"]:
                    got["readings"][n] = {**r, "stock": None, "delay": None, "r": None, "sum": None, "aux": None}
            got["materializations"] = projs
            if len(self._built) >= MATERIALISED:
                self._built.pop(next(iter(self._built)))
            self._built[sig] = got
            self.stats["materialised"] += 1
            self.stats["work"] += BUILD
        return got

    def with_kinds(self, projs: list[dict]) -> list[dict]:
        """The materializations with the kinds the model's own fold gave their events (``kinds``: the name of the materialization
        that gave them, kept, so a family split stays split under whatever materializations the search makes)."""
        if not self.kinds:
            return projs
        by: dict = {}
        for e, (name, k) in self.kinds.items():
            by.setdefault(name, {})[e] = k
        names = {p["name"] for p in projs}
        extra = [{"name": n, "members": {}, "kinds": ks} for n, ks in by.items() if n not in names]
        return [{**p, "kinds": by.get(p["name"]) or {}} for p in projs] + extra

    def system(self, changes: list) -> dict:
        """The model a change set makes: its materializations built on, then its dynamics changes in order (one that no
        longer applies is skipped, and said)."""
        projs = self.materializations(changes)
        m = clone(self.materialise(projs))
        skipped = []
        for c in changes:
            if c.layer != "materializations":
                if c.apply(m, self) is False:
                    skipped.append(c.label())
        m["skipped"] = skipped
        return m

    def score(self, m: dict) -> float:
        self.stats["scored"] += 1
        self.stats["work"] += 1.0
        return self.scorer.score(m, use_cache=True)["total"]

    def detail(self, m: dict) -> dict:
        return self.scorer.score(m, use_cache=True)


def build(events: list[dict], materializations: list[dict], cut: float | None, step: float, memo: dict | None = None) -> dict:
    """Stage 1's layers (``dyninfer.infer`` without its predictor and score) on these materializations; ``memo``: what one
    search's builds share (``structure.gauged``'s)."""
    rec = Record(events, materializations, cut)
    rec.memo = memo                       # (the parts of a build that read only what another build has alike: shared)
    m = structure.build(rec, memo)
    m["record"] = rec
    lps.infer(rec, m)
    laws.drivers(rec, m, step)
    lps.orient(rec, m, step)
    return m


def clone(m: dict) -> dict:
    """A structure to change: its maps copied, each part a dict of its own (series and event lists shared)."""
    out = dict(m)
    for k in ("stocks", "flows", "loops", "readings"):
        out[k] = {n: dict(x) for n, x in (m.get(k) or {}).items()}
    for lp in out["loops"].values():
        lp["orient"] = dict(lp.get("orient") or {})
        lp["valves"] = list(lp.get("valves") or [])
    for x in out["flows"].values():
        if x.get("drivers") is not None:
            x["drivers"] = list(x["drivers"])
    return out

