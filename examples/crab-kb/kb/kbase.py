"""What the knowledge base's programs share: reading items from ergostat, saying events, and classic IR (a tokenizer and
Okapi BM25). Standard library only; no network, no AI."""

from __future__ import annotations

import json
import math
import os
import re
import shlex
import subprocess
import sys
from collections import Counter


def given() -> dict:
    """The run's input (section 9.1 of the SPEC): the taken item, the trigger, the goals. Empty when run by hand."""
    if sys.stdin is None or sys.stdin.isatty():
        return {}
    text = sys.stdin.read()
    try:
        return json.loads(text) if text.strip() else {}
    except ValueError:
        return {}


def items(materialization: str) -> list[dict]:
    """Every item of a materialization, as ergostat folds them (the record is the only store: invariant 10)."""
    cmd = shlex.split(os.environ.get("ERGOSTAT_CMD") or "ergostat")
    out = subprocess.run(cmd + ["item", "--materialization", materialization, "--json", "-n", "5000"],
                         capture_output=True, text=True, timeout=120)
    if out.returncode != 0:
        raise SystemExit(f"ergostat item --materialization {materialization}: {out.stderr.strip()[:300]}")
    return [i for i in json.loads(out.stdout).get("items", []) if i.get("materialization") == materialization]


def by_id(rows: list[dict]) -> dict[str, dict]:
    return {r["id"]: r for r in rows}


def f(item: dict, name: str, default=None):
    v = (item.get("fields") or {}).get(name)
    return default if v is None else v


def ids(value) -> list[str]:
    """A relation's value as a list of ids (a field may hold one id or a list)."""
    if value is None:
        return []
    return [value] if isinstance(value, str) else [str(v) for v in value]


def say(event: str, item: str, data: dict) -> None:
    print(json.dumps({"event": event, "item": item, "data": data}), flush=True)


def tell(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


# --- text -------------------------------------------------------------------------------------------------------

STOP = set("""a an and are as at be been but by can could do does for from had has have how i if in into is it its
may me my no not of on or so such than that the their them then there these they this to too was we were what when
where which who why will with would you your our out over up any all about after before more most some per one""".split())


def stem(w: str) -> str:
    """A light suffix strip, enough to join crab/crabs, molt/molting, open/opened."""
    for suf in ("ings", "ing", "edly", "ed", "es", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def words(text: str) -> list[str]:
    return [stem(w) for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if w not in STOP]


class BM25:
    """Okapi BM25 over a small corpus held in memory (k1 1.2, b 0.75)."""

    def __init__(self, docs: dict[str, str], k1: float = 1.2, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = {d: Counter(words(t)) for d, t in docs.items()}
        self.len = {d: sum(c.values()) for d, c in self.tf.items()}
        self.avg = (sum(self.len.values()) / len(self.len)) if self.len else 1.0
        df = Counter()
        for c in self.tf.values():
            df.update(c.keys())
        n = len(self.tf)
        self.idf = {w: math.log(1 + (n - k + 0.5) / (k + 0.5)) for w, k in df.items()}

    def score(self, query: str, doc: str) -> float:
        c, s = self.tf[doc], 0.0
        for w in set(words(query)):
            if w in c:
                tf = c[w]
                s += self.idf[w] * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * self.len[doc] / self.avg))
        return s

    def rank(self, query: str, skip: set[str] = frozenset()) -> list[tuple[str, float]]:
        r = [(d, self.score(query, d)) for d in self.tf if d not in skip]
        return sorted((x for x in r if x[1] > 0), key=lambda x: (-x[1], x[0]))
