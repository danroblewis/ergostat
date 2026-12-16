"""What propose-splits, rank and full-read share: reading items from ergostat, a question's scope, the graph of uses
read so far, and the measure of a split (its conductance). Standard library only; no network, no AI.

A split is two sides of a question's scope. Its measure is the uses that cross it divided by the uses touching its
smaller side (conductance, the textbook normalized cut): 0 when the two sides never use each other, 1 when everything
the smaller side does crosses. A split with nothing read on one side measures 0.5 (one use's worth of doubt added: Laplace's rule)."""

from __future__ import annotations

import json
import math
import os
import random
import shlex
import subprocess
import sys


def given() -> dict:
    if sys.stdin is None or sys.stdin.isatty():
        return {}
    text = sys.stdin.read()
    return json.loads(text) if text.strip() else {}


def items(materialization: str) -> list[dict]:
    """Every item of a materialization, as ergostat folds them (`$ERGOSTAT_READ items --all`, given to every run)."""
    if os.environ.get("ERGOSTAT_READ"):
        cmd = shlex.split(os.environ["ERGOSTAT_READ"]) + ["items", "--materialization", materialization, "--all"]
    else:
        cmd = shlex.split(os.environ.get("ERGOSTAT_CMD") or "ergostat") + [
            "item", "--materialization", materialization, "--json", "-n", "500"]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if out.returncode != 0:
        raise SystemExit(f"{' '.join(cmd)}: {out.stderr.strip()[:300]}")
    got = json.loads(out.stdout)
    got = got.get("items", []) if isinstance(got, dict) else got
    return [i for i in got if i.get("materialization") == materialization]


def f(item: dict, name: str, default=None):
    v = (item.get("fields") or {}).get(name)
    return default if v is None else v


def say(event: str, item: str | None, data: dict) -> None:
    line = {"event": event, "data": data}
    if item:
        line["item"] = item
    print(json.dumps(line), flush=True)


def in_scope(module: str, scope: str, flat: bool, is_pkg: bool) -> bool:
    """flat: the files directly in the scope's folder (not its subpackages); else everything under it."""
    if flat:
        return not is_pkg and module.rsplit(".", 1)[0] == scope
    return module == scope or module.startswith(scope + ".")


def unit_of(target: str, units: set[str]) -> str | None:
    """The unit of the scope a used module belongs to: itself, or the nearest enclosing module in the scope."""
    t = target
    while t:
        if t in units:
            return t
        t = t.rsplit(".", 1)[0] if "." in t else ""
    return None


def edges(mods: dict[str, dict], units: set[str]) -> dict[tuple[str, str], float]:
    """(from, to) -> uses, for every module read (its `uses`), both ends in the scope."""
    w: dict[tuple[str, str], float] = {}
    for m, d in mods.items():
        if m not in units or not d.get("uses"):
            continue
        for t, n in d["uses"].items():
            u = unit_of(t, units)
            if u and u != m:
                w[(m, u)] = w.get((m, u), 0) + n
    return w


def measure(w: dict, side: dict[str, int]) -> tuple[float, float, float, float]:
    """(score, cut, vol of side 0, vol of side 1): conductance, the uses crossing over the uses touching the smaller side."""
    cut = 0.0
    vol = [0.0, 0.0]
    for (a, b), n in w.items():
        sa, sb = side.get(a, 0), side.get(b, 0)
        vol[sa] += n
        vol[sb] += n
        if sa != sb:
            cut += n
    return smoothed(cut, vol[0], vol[1]), cut, vol[0], vol[1]


def smoothed(cut: float, v0: float, v1: float) -> float:
    """Conductance with one use's worth of doubt (Laplace): a split with nothing read on a side measures 0.5."""
    return (cut + 1.0) / (min(v0, v1) + 2.0)


def mincut(units: list[str], w: dict, floor: float = 0.1, seed: int = 0) -> dict[str, int]:
    """A two-way split of least conductance, each side holding at least `floor` of the uses: a spectral sweep (the
    Fiedler vector by power iteration), then single moves while they lower the measure. Modules with no known uses go
    to the larger side. Side 1 is the smaller one."""
    nbr: dict[str, dict[str, float]] = {u: {} for u in units}
    for (a, b), n in w.items():
        nbr[a][b] = nbr[a].get(b, 0) + n
        nbr[b][a] = nbr[b].get(a, 0) + n
    linked = [u for u in units if nbr[u]]
    side = {u: 0 for u in units}
    if len(linked) < 4:
        return side
    deg = {u: sum(nbr[u].values()) for u in linked}
    total = sum(deg.values())
    c = 2 * max(deg.values()) + 1
    rnd = random.Random(seed)
    v = {u: rnd.random() - 0.5 for u in linked}
    for _ in range(300):
        mean = sum(v.values()) / len(v)
        v = {u: x - mean for u, x in v.items()}
        nv = {u: c * v[u] - (deg[u] * v[u] - sum(n * v[x] for x, n in nbr[u].items())) for u in linked}
        norm = math.sqrt(sum(x * x for x in nv.values())) or 1.0
        v = {u: x / norm for u, x in nv.items()}
    order = sorted(linked, key=lambda u: v[u])

    def ok(s):
        _, _, v0, v1 = measure(w, s)
        return min(v0, v1) >= floor * total

    best = None
    for k in range(1, len(order)):
        s = {u: (1 if i < k else 0) for i, u in enumerate(order)}
        if not ok(s):
            continue
        score = measure(w, s)[0]
        if best is None or score < best[0]:
            best = (score, s)
    if best is None:
        return side
    s = best[1]
    score = best[0]
    moved = True
    while moved:
        moved = False
        for u in linked:
            s[u] ^= 1
            new = measure(w, s)[0]
            if new < score - 1e-12 and ok(s):
                score, moved = new, True
            else:
                s[u] ^= 1
    _, _, v0, v1 = measure(w, s)
    if v1 > v0:
        s = {u: 1 - x for u, x in s.items()}
    side.update(s)
    return side


def prefix_group(units: list[str], least: int = 3) -> tuple[str, list[str]] | None:
    """The largest group of modules whose short names share a prefix (a word before `_`, or the first four letters or
    more), at least `least` of them and at most half the scope."""
    names = {u: u.rsplit(".", 1)[-1] for u in units}
    groups: dict[str, list[str]] = {}
    for u, n in names.items():
        if n.startswith("__"):
            continue
        for k in range(4, len(n) + 1):
            groups.setdefault(n[:k], []).append(u)
    best = None
    for p, g in groups.items():
        if least <= len(g) <= len(units) / 2 and (best is None or (len(g), len(p)) > (len(best[1]), len(best[0]))):
            best = (p, g)
    return (best[0].rstrip("_"), sorted(best[1])) if best else None


def short(m: str) -> str:
    return m.rsplit(".", 1)[-1]
