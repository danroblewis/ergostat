"""The validation gate for the page solver's terms (ARCHITECTURE §4.5, §7; invariant 14), offline, stdlib only.

A term's status is ``proposed → component-validated → admitted → retired`` and lives in its status file,
``ergostat/web/ui/src/lib/layout/status/<id>.json``, which the page's registry (``lib/layout/registry.ts``) reads: a
term votes only when its file says ``admitted``. This module is the common way for a reader-model module (M1 eye
density ... M8 coverage) to say how its term was tested and to write the numbers down:

    from ergostat.layout import gate

    g = gate.Gate(term="m1.prior", module="M1", currency="E", level="page",
                  metric="information gain over the centre prior (bits/fixation)", higher_is_better=True,
                  dataset=gate.Dataset("UEyes", licence="CC BY 4.0", shippable=True, unit="image"),
                  baseline="centre-bias prior alone", ceiling="split-half human consistency")
    train, test = gate.split(ids, test=0.3, seed="m1.prior")          # by image, deterministic
    ... fit on train ...
    r = g.score(model=[...], baseline=[...], ceiling=[...], items=test)  # per held-out item, paired
    g.transfer(gate.Dataset("FiWI", licence="unstated", shippable=False), model=[...], baseline=[...])
    g.record(r, fitted="2026-12-06 scripts/fit_m1.py", sources=["Clarke & Tatler 2014"])   # status file + history
    print(g.card(r))                                                    # the card's numbers, in markdown

What ``record`` may do: write the gate's numbers, and move a ``proposed`` term to ``component-validated`` when its
held-out score beats the baseline by more than two bootstrap standard errors of the paired difference (and every
transfer it was given does not fall below its baseline), unless its file's ``scope`` says its data cover one screen
only (``{"screens": "one"}``: such a term stays proposed for pages taller than a screen). It never admits a term: ``admitted`` is the owner's decision
(``set_status(..., by="owner")``). A term fitted on data that may not ship (research only) is marked
``shippable: false`` and its parameters stay out of the repository until the owner decides (ARCHITECTURE §9).

``python -m ergostat.layout.gate status`` prints every term's status; ``sync`` writes ``status/index.ts`` from the
status files (the page imports them statically).
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import math
import random
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

STATUS_DIR = Path(__file__).resolve().parent.parent / "web" / "ui" / "src" / "lib" / "layout" / "status"
STATUSES = ("proposed", "component-validated", "admitted", "retired")
CURRENCIES = ("F", "A", "E", "C", "hard", "aspiration")
LEVELS = ("cell", "row", "page", "critic")
MODULES = ("M1", "M2", "M3", "M4", "M5", "M6", "M7", "M8", "author")


# ---------------------------------------------------------------------------------------------------------------
# datasets and splits

@dataclass(frozen=True)
class Dataset:
    name: str
    licence: str
    #: may parameters fitted on it ship in the repository (CC BY 4.0, CC0, BSD, MIT: yes; research only: no)
    shippable: bool
    #: what one item is (the split is by it: an image, a page, a viewer)
    unit: str = "image"
    url: str = ""


def split(ids, test: float = 0.3, seed: str = "") -> tuple[list[str], list[str]]:
    """A deterministic split by item id (a hash of seed and id, never Python's hash): ``(train, test)``, each sorted."""
    tr, te = [], []
    for i in sorted({str(x) for x in ids}):
        h = int.from_bytes(hashlib.sha256(f"{seed}|{i}".encode()).digest()[:8], "big") / 2**64
        (te if h < test else tr).append(i)
    return tr, te


# ---------------------------------------------------------------------------------------------------------------
# metrics (plain lists of floats; stdlib)

def mean(xs) -> float:
    xs = list(xs)
    return sum(xs) / len(xs) if xs else float("nan")


def bootstrap_se(xs, n: int = 1000, seed: int = 0) -> float:
    """The bootstrap standard error of the mean (fixed seed)."""
    xs = list(xs)
    if len(xs) < 2:
        return float("inf")
    rnd = random.Random(seed)
    ms = [mean(rnd.choice(xs) for _ in xs) for _ in range(n)]
    m = mean(ms)
    return math.sqrt(sum((x - m) ** 2 for x in ms) / (n - 1))


def kendall_tau(a, b) -> float:
    """Kendall's τ-b between two score lists over the same items."""
    n = len(a)
    conc = disc = ta = tb = 0
    for i in range(n):
        for j in range(i + 1, n):
            x, y = a[i] - a[j], b[i] - b[j]
            if x == 0 and y == 0:
                continue
            if x == 0:
                ta += 1
            elif y == 0:
                tb += 1
            elif (x > 0) == (y > 0):
                conc += 1
            else:
                disc += 1
    d = math.sqrt((conc + disc + ta) * (conc + disc + tb))
    return (conc - disc) / d if d else 0.0


def pearson(a, b) -> float:
    ma, mb = mean(a), mean(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))
    return num / den if den else 0.0


def nss(saliency, fixated) -> float:
    """Normalised scanpath saliency: the z-scored map's mean at fixated cells (``saliency``: flat list over cells;
    ``fixated``: the cell indices fixated)."""
    m = mean(saliency)
    sd = math.sqrt(mean((x - m) ** 2 for x in saliency)) or 1.0
    return mean((saliency[i] - m) / sd for i in fixated)


def auc(pos, neg) -> float:
    """Area under the ROC curve: P(a positive's score > a negative's), ties half (shuffled AUC: ``neg`` drawn at other
    images' fixations)."""
    if not pos or not neg:
        return float("nan")
    allv = sorted([(v, 1) for v in pos] + [(v, 0) for v in neg])
    rank, i, rsum = 1, 0, 0.0
    while i < len(allv):
        j = i
        while j < len(allv) and allv[j][0] == allv[i][0]:
            j += 1
        r = (rank + rank + (j - i) - 1) / 2
        rsum += r * sum(1 for k in range(i, j) if allv[k][1])
        rank += j - i
        i = j
    npos, nneg = len(pos), len(neg)
    return (rsum - npos * (npos + 1) / 2) / (npos * nneg)


def information_gain(p_model, p_base, eps: float = 1e-12) -> float:
    """Mean information gain (bits per observation) of a model over a baseline, from each observation's probability
    under each (Kümmerer et al. 2015)."""
    return mean(math.log2(max(m, eps)) - math.log2(max(b, eps)) for m, b in zip(p_model, p_base))


# ---------------------------------------------------------------------------------------------------------------
# the gate

@dataclass
class Result:
    metric: str
    n: int
    model: float
    baseline: float
    ceiling: float | None
    #: the paired difference model − baseline (sign-corrected: positive is better) and its bootstrap SE
    gain: float
    gain_se: float
    #: where the model sits between the baseline (0) and the ceiling (1)
    normalised: float | None
    passed: bool
    transfer: dict = field(default_factory=dict)


@dataclass
class Gate:
    term: str
    module: str
    metric: str
    dataset: Dataset
    baseline: str
    ceiling: str = ""
    higher_is_better: bool = True
    currency: str = "F"
    level: str = "page"
    #: the paired gain must exceed this many bootstrap SEs (ARCHITECTURE §7: two)
    margin_se: float = 2.0
    transfers: dict = field(default_factory=dict)

    def __post_init__(self):
        assert self.module in MODULES, self.module
        assert self.currency in CURRENCIES, self.currency
        assert self.level in LEVELS, self.level

    def _paired(self, model, baseline):
        s = 1 if self.higher_is_better else -1
        return [s * (m - b) for m, b in zip(model, baseline)]

    def score(self, model, baseline, ceiling=None, items=None) -> Result:
        """Score per held-out item: ``model``, ``baseline`` (and ``ceiling``) are the metric per item, paired."""
        assert len(model) == len(baseline), "model and baseline are paired per item"
        d = self._paired(model, baseline)
        g, se = mean(d), bootstrap_se(d)
        m, b = mean(model), mean(baseline)
        c = mean(ceiling) if ceiling else None
        norm = (m - b) / (c - b) if c is not None and c != b else None
        return Result(self.metric, len(model), m, b, c, g, se, norm, passed=g > self.margin_se * se)

    def transfer(self, ds: Dataset, model, baseline, ceiling=None) -> dict:
        """A cross-dataset check (never fitted on it): it must not fall below its baseline."""
        d = self._paired(model, baseline)
        t = {"dataset": ds.name, "licence": ds.licence, "n": len(model), "model": mean(model), "baseline": mean(baseline),
             "ceiling": mean(ceiling) if ceiling else None, "gain": mean(d), "gain_se": bootstrap_se(d),
             "passed": mean(d) >= 0}
        self.transfers[ds.name] = t
        return t

    def record(self, r: Result, fitted: str = "", sources: list[str] | None = None, now: str | None = None) -> dict:
        """Write the gate's numbers into the term's status file; a passing ``proposed`` term becomes
        ``component-validated`` (never ``admitted``)."""
        r.transfer = dict(self.transfers)
        rec = load(self.term) or new_record(self.term, self.module, self.currency, self.level)
        passed = r.passed and all(t["passed"] for t in r.transfer.values())
        rec["provenance"] = {"kind": "inferred", "sources": sources or rec.get("provenance", {}).get("sources", []),
                             "dataset": self.dataset.name, "licence": self.dataset.licence,
                             "shippable": self.dataset.shippable, "fitted": fitted,
                             "heldOut": {"metric": self.metric, "value": r.model, "baseline": r.baseline,
                                         "ceiling": r.ceiling, "baselineIs": self.baseline, "ceilingIs": self.ceiling,
                                         "transfer": {k: {"value": v["model"], "baseline": v["baseline"],
                                                          "ceiling": v["ceiling"]} for k, v in r.transfer.items()}}}
        rec["gate"] = {**asdict(r), "passed": passed, "unit": self.dataset.unit, "at": now or _today()}
        # (a term whose gate data cover one screen only, `scope.screens: "one"`, stays proposed however well it passes:
        # its numbers say nothing of a page taller than a screen; the owner, 2026-12-06. A gate on multi-screen data
        # lifts it by writing its own scope.)
        if passed and rec["status"] == "proposed" and (rec.get("scope") or {}).get("screens") == "one":
            pass
        elif passed and rec["status"] == "proposed":
            _move(rec, "component-validated", "gate", f"held-out gain {r.gain:.4g} > {self.margin_se:g} SE ({r.gain_se:.3g})", now)
        elif not passed and rec["status"] == "component-validated":
            _move(rec, "proposed", "gate", "the gate no longer passes", now)
        save(rec)
        return rec

    def card(self, r: Result) -> str:
        """The card's numbers, in markdown."""
        f = lambda x: "–" if x is None else f"{x:.4g}"
        lines = [f"**{self.term}** ({self.module}, {self.currency}, {self.level}): {self.metric}, held out on "
                 f"{self.dataset.name} ({self.dataset.licence}{'' if self.dataset.shippable else ', research only'}), "
                 f"n = {r.n} {self.dataset.unit}s",
                 "", "| | model | baseline | ceiling | gain ± SE | between baseline and ceiling | passed |",
                 "|---|---|---|---|---|---|---|",
                 f"| {self.dataset.name} | {f(r.model)} | {f(r.baseline)} ({self.baseline}) | {f(r.ceiling)} "
                 f"{'(' + self.ceiling + ')' if self.ceiling else ''} | {f(r.gain)} ± {f(r.gain_se)} | {f(r.normalised)} "
                 f"| {'yes' if r.passed else 'no'} |"]
        for k, t in self.transfers.items():
            lines.append(f"| {k} (transfer) | {f(t['model'])} | {f(t['baseline'])} | {f(t['ceiling'])} | "
                         f"{f(t['gain'])} ± {f(t['gain_se'])} | | {'yes' if t['passed'] else 'no'} |")
        return "\n".join(lines)


# ---------------------------------------------------------------------------------------------------------------
# the status files

def _today() -> str:
    return _dt.date.today().isoformat()


def path_of(term: str) -> Path:
    assert term and "/" not in term and not term.startswith("."), term
    return STATUS_DIR / f"{term}.json"


def load(term: str) -> dict | None:
    p = path_of(term)
    return json.loads(p.read_text()) if p.exists() else None


def all_records() -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(STATUS_DIR.glob("*.json"))]


def new_record(term: str, module: str, currency: str, level: str, status: str = "proposed", placeholder: bool = False,
               says: str = "") -> dict:
    assert status in STATUSES and module in MODULES and currency in CURRENCIES and level in LEVELS
    return {"id": term, "status": status, "module": module, "currency": currency, "level": level,
            "placeholder": placeholder, "says": says, "proposal": "" if placeholder else f"docs/solver/proposals/{term}.md",
            "provenance": {}, "gate": None, "history": []}


def save(rec: dict) -> None:
    STATUS_DIR.mkdir(parents=True, exist_ok=True)
    path_of(rec["id"]).write_text(json.dumps(rec, indent=2, ensure_ascii=False) + "\n")


def _move(rec: dict, status: str, by: str, why: str, now: str | None = None) -> None:
    rec["history"].append({"from": rec["status"], "to": status, "by": by, "on": now or _today(), "why": why})
    rec["status"] = status


def set_status(term: str, status: str, by: str, why: str, now: str | None = None) -> dict:
    """Move a term by a decision: ``admitted`` only by the owner, and only from ``component-validated``."""
    assert status in STATUSES, status
    rec = load(term)
    assert rec is not None, f"no status file for {term}"
    if status == "admitted":
        assert by == "owner", "a term is admitted only by the owner's decision (invariant 14)"
        assert rec["status"] == "component-validated" or rec.get("placeholder"), "only a validated term is admitted"
    _move(rec, status, by, why, now)
    save(rec)
    return rec


def ident(term: str) -> str:
    return "s_" + "".join(c if c.isalnum() else "_" for c in term)


def sync() -> Path:
    """Write ``status/index.ts`` (a static import of every status file: the page and esbuild need no glob)."""
    recs = all_records()
    out = ["/* GENERATED by `python -m ergostat.layout.gate sync` from the status files beside it: do not edit by hand.",
           "   One file per term (<id>.json): its status (proposed, component-validated, admitted, retired), its gate's",
           "   numbers and its history. The registry (../registry.ts) reads a term's status from here. */", ""]
    for r in recs:
        out.append(f'import {ident(r["id"])} from "./{r["id"]}.json";')
    out += ["", "export interface StatusRecord {",
            "  id: string; status: string; module?: string; currency?: string; level?: string; placeholder?: boolean;",
            "  says?: string; proposal?: string; provenance?: unknown; gate?: unknown; history?: unknown[];", "}", "",
            "export const STATUS: Record<string, StatusRecord> = {"]
    for r in recs:
        out.append(f'  "{r["id"]}": {ident(r["id"])} as StatusRecord,')
    out += ["};", ""]
    p = STATUS_DIR / "index.ts"
    p.write_text("\n".join(out))
    return p


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "status"
    if cmd == "sync":
        print(sync())
    elif cmd == "status":
        for r in all_records():
            g = r.get("gate") or {}
            print(f'{r["id"]:28} {r["status"]:20} {r["module"]:6} {r["currency"]:10} {r["level"]:6} '
                  f'{"placeholder" if r.get("placeholder") else ""}{(" gate " + ("passed" if g.get("passed") else "failed")) if g else ""}')
    else:
        print("usage: python -m ergostat.layout.gate [status|sync]", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
