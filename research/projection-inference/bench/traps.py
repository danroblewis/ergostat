"""The known traps of the score every structure search climbs (``projinfer.score.judge``), on the synthetic cases:
each case's true structure (its answer key) against the same structure with one known mistake made, scored the old way
(the bits alone: each kind's prequential code apart, its key fields left uncoded, plus the prior, as the strategies
scored before 2026-12-02) and by ``judge`` (one code of every event, the object coded once under one key, the blunt
invariants and the held-out prediction). A trap "wins" when it scores fewer bits than the truth.

    uv run python traps.py [--size small] [--suite tuning|heldout|all] [--conditions names,blind] [--data DIR]

The traps: a key of few values (``host``); a constant (``env``); one event an object (``request_id``); two kinds of
object that share an id merged (a CI run and the rollout named by its number); two kinds whose objects never meet
merged; a number that restarts in each organisation as the whole key; one lifecycle cut into two kinds; a field left
uncoded by calling it part of the key."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[2]))

import bench as bn  # noqa: E402
import blind as bl  # noqa: E402

from ergostat.numbers.projinfer import score as sc  # noqa: E402


def flat(d, pre="data", out=None) -> dict:
    out = {} if out is None else out
    if isinstance(d, dict):
        for k, v in d.items():
            flat(v, f"{pre}.{k}", out)
    elif not isinstance(d, list) and d is not None:
        out[pre] = str(d)
    return out


class Case:
    def __init__(self, events, truth, key):
        self.events = sorted(events, key=lambda e: (float(e["time"]), e["id"]))
        self.truth, self.key = truth, key
        self.vals = [flat(e.get("data")) for e in self.events]
        self.cls = [f"{e.get('source')}/{e.get('type')}" for e in self.events]
        self.times = [float(e["time"]) for e in self.events]
        self.of = [truth.get(e["id"]) or [] for e in self.events]
        self.types = key["types"]
        self.n_fields = len({p for v in self.vals for p in v})
        self.meta = {}
        for v in self.vals[:50]:
            for p in v:
                if p.count(".") == 2:
                    self.meta.setdefault(p, set()).add(v[p])

    def meta_path(self, values: int) -> str | None:
        """The meta field (every event's) of about ``values`` values: the host (few), the constant (1), the request id
        (one an event)."""
        got = []
        for p in self.meta:
            vs = {v.get(p) for v in self.vals} - {None}
            if all(p in v for v in self.vals[:200]):
                got.append((abs(len(vs) - values), p))
        return min(got)[1] if got else None

    def kp(self, T, c):
        return tuple((self.types.get(T) or {}).get("keys", {}).get(c) or ())

    def truth_struct(self) -> dict:
        """event index -> [(kind, object, key paths)]."""
        return {i: [(T, O, self.kp(T, self.cls[i])) for T, O, _ in of] for i, of in enumerate(self.of)}

    def largest(self, multi=False):
        n = Counter(T for of in self.of for T, _, _ in of)
        for T, _ in n.most_common():
            if not multi or len(self.types[T]["keys"]) >= 2:
                return T
        return None


def entries(c: Case, st: dict) -> list:
    out = []
    for i in range(len(c.events)):
        got = st.get(i) or []
        if not got:
            out.append(sc.entry(i, c.times[i], c.cls[i], vals=c.vals[i]))
        for k, o, key in got:
            out.append(sc.entry(i, c.times[i], c.cls[i], k, o, None, c.vals[i], key))
    return out


def prior(c: Case, st: dict) -> float:
    kinds, cls, named = set(), set(), set()
    for i, got in st.items():
        for k, o, key in got:
            kinds.add(k)
            cls.add((k, c.cls[i]))
            named |= {(k, p) for p in key}
    return sc.prior(len(kinds), len(cls), len(named), 0, len(set(c.cls)), c.n_fields)


def old_bits(c: Case, st: dict, extra_key=None) -> float:
    """The bits alone, as the strategies scored before: each kind's code apart (its key fields, every class's,
    uncoded once its object is named), the events no kind takes coded raw, the prior."""
    by = {}
    keys = {}
    taken = set()
    for i, got in st.items():
        for k, o, key in got:
            by.setdefault(k, []).append((c.times[i], o, c.cls[i], None, c.vals[i]))
            keys.setdefault(k, set()).update(key)
            if extra_key and k == extra_key[0]:
                keys[k].add(extra_key[1])
            taken.add(i)
    total = prior(c, st)
    for k, stream in by.items():
        total += sc.code(stream, key_fields=keys[k])["bits"]
    rest = [(c.times[i], None, c.cls[i], None, c.vals[i]) for i in range(len(c.events)) if i not in taken]
    if rest:
        total += sc.code(rest)["bits"]
    return total


def traps(c: Case, name: str) -> dict:
    """Each trap of this case: the structure with the mistake made, and (for the uncoded field) the extra key."""
    out = {}
    base = c.truth_struct()
    big = c.largest()
    if big is None:
        return out
    for label, values in (("host", 6), ("constant", 1), ("records", 10 ** 9)):
        p = c.meta_path(values)
        if p is None:
            continue
        st = {i: [(k, c.vals[i].get(p, "?") if k == big else o, (p,) if k == big else key) for k, o, key in got]
              for i, got in base.items()}
        out[f"{label} key ({big.split(':')[-1]})"] = (st, None)
    ts = list(c.types)
    case = name.rsplit("-", 1)[0]
    if case in ("shared", "mix"):
        run = next((t for t in ts if t.endswith(":run")), None)
        roll = next((t for t in ts if t.endswith(":rollout")), None)
        if run and roll:
            out["run and rollout merged (one id)"] = ({i: [(run if k == roll else k, o, key) for k, o, key in got]
                                                      for i, got in base.items()}, None)
        iss = next((t for t in ts if t.endswith(":issue")), None)
        pul = next((t for t in ts if t.endswith(":pull")), None)
        if iss and pul:
            out["issues and pulls merged (never meet)"] = ({i: [(iss if k == pul else k, o, key) for k, o, key in got]
                                                           for i, got in base.items()}, None)
    if case in ("composite2", "mix"):
        tk = next((t for t in ts if t.endswith(":ticket")), None)
        if tk:
            st = {}
            for i, got in base.items():
                row = []
                for k, o, key in got:
                    if k == tk:
                        num = [p for p in key if p.endswith(".number") or "number" in p] or list(key[-1:])
                        row.append((k, c.vals[i].get(num[0], "?"), tuple(num[:1])))
                    else:
                        row.append((k, o, key))
                st[i] = row
            out["ticket keyed by its number alone"] = (st, None)
    mb = c.largest(multi=True)
    if mb:
        fams = sorted(c.types[mb]["keys"])
        half = set(fams[len(fams) // 2:])
        out[f"lifecycle cut ({mb.split(':')[-1]})"] = ({i: [((k + "#2") if k == mb and c.cls[i] in half else k, o, key)
                                                            for k, o, key in got] for i, got in base.items()}, None)
        host = c.meta_path(6)            # (a field on every event, not the object's: called part of its key)
        if host:
            out[f"field left uncoded ({mb.split(':')[-1]})"] = (base, (mb, host))
    return out


def run(cases, conds, data: Path, size: str) -> list:
    rows = []
    for kind, case, seed in cases:
        if kind != "syn" or case == "logtext":     # (logtext's ids are inside its messages: not this harness's)
            continue
        d = bn.make_one(data, size, kind, case, seed)
        events, truth, key = bn.load(d)
        name = bn.ds_name(kind, case, seed)
        for cond in conds:
            if cond == "blind":
                b = bl.Blind()
                evs, k = [b.event(e) for e in events], b.key(key)
            else:
                evs, k = events, key
            c = Case(evs, truth, k)
            base = c.truth_struct()
            ref = sc.reference(entries(c, base))
            t_old, t_new = old_bits(c, base), sc.judge(entries(c, base), prior(c, base), ref)
            for label, (st, extra) in traps(c, name).items():
                o = old_bits(c, st, extra)
                if extra:              # (the key claims a field the object does not hold: judge codes it still)
                    e_ = [x[:7] + (x[7] + (extra[1],),) if x[3] == extra[0] else x for x in entries(c, st)]
                else:
                    e_ = entries(c, st)
                n = sc.judge(e_, prior(c, st), ref)
                rows.append({"dataset": name, "cond": cond, "trap": label,
                             "old": round((o - t_old) / len(c.events), 4),
                             "new": round((n["bits"] - t_new["bits"]) / len(c.events), 4),
                             "blunt": round(n["blunt"] - t_new["blunt"], 4),
                             "why": ", ".join(f"{w} {v:g}" for w, v in n["parts"].items() if w != "unexplained")})
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", default="all", choices=["tuning", "heldout", "all"])
    ap.add_argument("--size", default="small")
    ap.add_argument("--conditions", default="names,blind")
    ap.add_argument("--data", default=str(HERE / "data"))
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    rows = run(bn.datasets(a.suite), a.conditions.split(","), Path(a.data), a.size)
    print(f"{'dataset':14} {'cond':5} {'trap':42} {'old':>8} {'new':>8} {'blunt':>7}  (bits an event over the truth; "
          f"negative: the trap wins)")
    for r in rows:
        print(f"{r['dataset']:14} {r['cond']:5} {r['trap'][:42]:42} {r['old']:8.3f} {r['new']:8.3f} {r['blunt']:7.3f}  "
              f"{r['why'][:70]}")
    old_wins = sum(r["old"] < 0 for r in rows)
    new_wins = sum(r["new"] < 0 for r in rows)
    print(f"\ntraps scoring better than the truth: old {old_wins} of {len(rows)}, judge {new_wins} of {len(rows)}")
    if a.out:
        Path(a.out).write_text(json.dumps(rows, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
