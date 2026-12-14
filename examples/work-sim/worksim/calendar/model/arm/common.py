"""Shared by the arm's programs: the world's folders, reading the record, BM25 over the plant's sections.

The arm reads only WORLD/plant and WORLD/inbox (what the person has on disk). It never reads WORLD/oracle."""

import json
import math
import os
import re
import shlex
import subprocess
import sys
from collections import Counter
from pathlib import Path

try:  # under a replay, importing ergostat makes time.time() read the virtual clock
    import ergostat  # noqa: F401
except ImportError:
    pass

WORLD = Path(os.environ.get("SIM_WORLD", Path(__file__).resolve().parents[1] / "world"))
WORD = re.compile(r"[a-z][a-z0-9_]+")
STOP = set("the a an and or of to in is it be for on that this with as are by we not should can if when from at "
           "which there would but have has was do so than then they their its into any all may must also more".split())


def toks(text: str) -> list[str]:
    return [w for w in WORD.findall(text.lower()) if w not in STOP]


def inbox_text(ref: str) -> str:
    try:
        return (WORLD / "inbox" / f"{ref.replace('/', '-')}.md").read_text()
    except OSError:
        return ""


class BM25:
    def __init__(self, docs: dict[str, str], k1: float = 1.4, b: float = 0.75):
        self.ids = list(docs)
        self.tf = [Counter(toks(docs[i])) for i in self.ids]
        self.len = [sum(t.values()) or 1 for t in self.tf]
        self.avg = sum(self.len) / max(len(self.len), 1)
        df = Counter(w for t in self.tf for w in t)
        n = len(self.ids)
        self.idf = {w: math.log(1 + (n - d + 0.5) / (d + 0.5)) for w, d in df.items()}
        self.k1, self.b = k1, b

    def rank(self, query: str, k: int = 3) -> list[tuple[str, float]]:
        q = Counter(toks(query))
        scores = []
        for i, tf in enumerate(self.tf):
            s = 0.0
            for w in q:
                if w in tf:
                    f = tf[w]
                    s += self.idf[w] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.len[i] / self.avg))
            scores.append((self.ids[i], round(s, 3)))
        scores.sort(key=lambda x: -x[1])
        return scores[:k]


def plant_index() -> BM25:
    docs = {}
    with open(WORLD / "plant" / "sections.jsonl") as fh:
        for line in fh:
            s = json.loads(line)
            docs[s["id"]] = f"{s['path']} {s['title']} {s['title']} {s['text']}"
    return BM25(docs)


def cmd() -> list[str]:
    return shlex.split(os.environ.get("ERGOSTAT_CMD", "ergostat"))


def items(materialization: str) -> list[dict]:
    got = subprocess.run([*cmd(), "item", "--materialization", materialization, "--json", "-n", "10000"], capture_output=True, text=True)
    try:
        d = json.loads(got.stdout or "[]")
    except ValueError:
        return []
    return d if isinstance(d, list) else d.get("items", [])


def given() -> dict:
    try:
        return json.load(sys.stdin)
    except ValueError:
        return {}


def say(event: str, item: str, data: dict) -> None:
    print(json.dumps({"event": event, "item": item, "data": data}), flush=True)
