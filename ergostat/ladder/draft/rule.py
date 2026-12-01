"""A rule distilled from a role's kept runs, with no AI (docs/proposals/role-decomposition.md §2, the rung table's
**rule**: "the threshold or lookup on one or two input fields that reproduces the most of what the role did").

What a run made is said as its **outcome**: its decision word, the outputs it commanded and its events, an event about
the run's own item said as about ``$item`` (so "the ticket it was given is sorted refund" is one outcome over many
tickets). A run that drafted or asked for an action has no outcome a rule can give: such a role gets no rule.

Its input is said as **fields**: every scalar of its input (the event that started it, the item it took, its readings),
flattened (``event.data.plan``). For each field, and each pair of the fields that do best alone, a **lookup** (each
value to the outcome most often made with it; one seen once is judged by the rest, left out, so a field unique to each
run never looks right); for a number, a **threshold** (below and above it, the outcome most often made); and **always**
(one outcome, whatever the input). The one that reproduces the most kept runs wins, the simpler on a tie; it is offered
only when it reproduces at least ``SHARE`` of them (``run.py``).

``python -m ergostat.ladder.draft.rule FILE`` is the rule as a block: its input on standard input, its outcome printed as
the role's lines would be."""

from __future__ import annotations

import json
import sys
from collections import Counter

SHARE = 0.95                  # the share of kept runs a rule must reproduce to be offered
SKIP = ("block", "type", "trigger", "outputs", "messages", "reviewer", "discovery", "ladder", "goals")
DEPTH = 4
LONGEST = 200                 # characters of a text field taken as a value (longer: free text, no field)
MOST_VALUES = 50              # a lookup's table, at most
PAIRS_OF = 8                  # the fields that do best alone, paired


def fields(ctx: dict) -> dict:
    """The input's scalars, flattened: ``{"event.data.plan": "pro", "item": "ticket/3"}``."""
    out: dict = {}

    def walk(x, at: str, depth: int) -> None:
        if isinstance(x, dict):
            if depth >= DEPTH:
                return
            for k, v in x.items():
                if not at and k in SKIP:
                    continue
                walk(v, f"{at}.{k}" if at else str(k), depth + 1)
        elif isinstance(x, list):
            return
        elif x is None or isinstance(x, bool | int | float) or (isinstance(x, str) and len(x) <= LONGEST):
            out[at] = x
    walk(ctx, "", 0)
    return out


def item_of(ctx: dict) -> str | None:
    it = ctx.get("item")
    if isinstance(it, str):
        return it
    ev = ctx.get("event")
    return ev.get("item") if isinstance(ev, dict) and isinstance(ev.get("item"), str) else None


def _named(it, fs: dict | None) -> str | None:
    """An event's item said by the input field that names it: ``ticket/{event.data.ticket.id}`` for ``ticket/812``
    when the input's ``event.data.ticket.id`` is 812 (a field ending in ``id`` first, then by name)."""
    if not fs or not isinstance(it, str) or "/" not in it:
        return None
    head, _, tail = it.rpartition("/")
    hits = sorted((f for f, v in fs.items() if v is not None and not isinstance(v, bool) and str(v) == tail and tail),
                  key=lambda f: (not f.lower().endswith("id"), f))
    return f"{head}/{{{hits[0]}}}" if hits else None


def outcome(made: dict, item: str | None, fs: dict | None = None) -> str | None:
    """What a run made, as one comparable word (JSON); None when it drafted or asked for an action. An event about the
    run's own item is about ``$item``; one about an item an input field names, about that field (``_named``)."""
    if made.get("drafts") or made.get("actions"):
        return None
    evs = [{**{k: v for k, v in e.items() if k != "item"},
            "item": "$item" if item and e.get("item") == item else _named(e.get("item"), fs) or e.get("item")}
           for e in made.get("events") or []]
    return json.dumps({"outs": made.get("outs") or {}, "verdict": made.get("verdict"), "events": evs}, sort_keys=True)


def _item(it, item: str | None, fs: dict | None):
    if it == "$item":
        return item
    if isinstance(it, str) and "{" in it and fs is not None:
        head, _, tail = it.rpartition("/")
        if tail.startswith("{") and tail.endswith("}") and fs.get(tail[1:-1]) is not None:
            return f"{head}/{fs[tail[1:-1]]}"
    return it


def lines(out: dict, item: str | None, fs: dict | None = None) -> list[dict]:
    """An outcome as the role's output lines (``fs``: the input's fields, for an item an input field names)."""
    got = [{"decision": out["verdict"]}] if out.get("verdict") else []
    for k, v in (out.get("outs") or {}).items():
        got.append({"out": k, "moved": v} if k.startswith("flow.") else {"out": k, "value": v})
    for e in out.get("events") or []:
        got.append({"event": e["type"], "item": _item(e.get("item"), item, fs),
                    "data": e.get("data") or {}, **{k: e[k] for k in ("patch", "set") if k in e}})
    return got


def _key(v) -> str:
    return json.dumps(v, sort_keys=True)


def _lookup(vals: list, outs: list[str], default: str) -> tuple[int, dict]:
    """(kept runs reproduced, each one judged without itself; the table)."""
    by: dict[str, Counter] = {}
    for v, o in zip(vals, outs, strict=True):
        by.setdefault(_key(v), Counter())[o] += 1
    hit = 0
    for v, o in zip(vals, outs, strict=True):
        c = by[_key(v)].copy()
        c[o] -= 1
        best = max(c.items(), key=lambda x: (x[1], x[0] == default))[0] if sum(c.values()) > 0 else default
        hit += best == o
    table = {k: c.most_common(1)[0][0] for k, c in by.items()}
    return hit, table


def _threshold(vals: list, outs: list[str]) -> tuple[int, float | None, str | None, str | None]:
    pts = sorted((float(v), o) for v, o in zip(vals, outs, strict=True))
    xs = sorted({x for x, _ in pts})
    best = (0, None, None, None)
    for a, b in zip(xs, xs[1:]):
        t = (a + b) / 2
        lo = Counter(o for x, o in pts if x < t).most_common(1)[0]
        hi = Counter(o for x, o in pts if x >= t).most_common(1)[0]
        hit = lo[1] + hi[1]
        if hit > best[0]:
            best = (hit, t, lo[0], hi[0])
    return best


def distill(kept: list[dict]) -> dict | None:
    """The rule that reproduces the most of the kept runs (``{"kind", "fields", ..., "reproduced": [k, n]}``), or None
    when a run made what no rule can give (a draft, an action) or nothing was kept."""
    rows = []
    for k in kept:
        ctx = k.get("input") or {}
        fs = fields(ctx)
        o = outcome(k.get("made") or {}, item_of(ctx), fs)
        if o is None:
            return None
        rows.append((fs, o))
    n = len(rows)
    if not n:
        return None
    outs = [o for _, o in rows]
    default = Counter(outs).most_common(1)[0][0]
    tried = [(outs.count(default), 0, {"kind": "always", "fields": [], "then": json.loads(default)})]
    names = sorted({f for fs, _ in rows for f in fs})
    alone = []
    for f in names:
        vals = [fs.get(f) for fs, _ in rows]
        distinct = len({_key(v) for v in vals})
        if distinct < 2:
            continue
        if distinct <= MOST_VALUES:
            hit, table = _lookup(vals, outs, default)
            alone.append((hit, f))
            tried.append((hit, 1, {"kind": "lookup", "fields": [f], "default": json.loads(default),
                                   "table": [{"when": [json.loads(k)], "then": json.loads(v)} for k, v in table.items()]}))
        if all(isinstance(v, int | float) and not isinstance(v, bool) for v in vals):
            hit, t, lo, hi = _threshold(vals, outs)
            if t is not None:
                tried.append((hit, 1, {"kind": "threshold", "fields": [f], "at": t, "below": json.loads(lo),
                                       "above": json.loads(hi), "default": json.loads(default)}))
    best = [f for _, f in sorted(alone, key=lambda x: -x[0])[:PAIRS_OF]]
    for i, a in enumerate(best):
        for b in best[i + 1:]:
            vals = [[fs.get(a), fs.get(b)] for fs, _ in rows]
            if len({_key(v) for v in vals}) > MOST_VALUES:
                continue
            hit, table = _lookup(vals, outs, default)
            tried.append((hit, 2, {"kind": "lookup", "fields": [a, b], "default": json.loads(default),
                                   "table": [{"when": json.loads(k), "then": json.loads(v)} for k, v in table.items()]}))
    hit, _, rule = max(tried, key=lambda x: (x[0], -x[1]))
    return {**rule, "reproduced": [hit, n]}


def decide(rule: dict, ctx: dict) -> dict:
    """The rule's outcome for an input."""
    fs = fields(ctx)
    kind = rule.get("kind")
    if kind == "always":
        return rule["then"]
    vals = [fs.get(f) for f in rule.get("fields") or []]
    if kind == "threshold":
        v = vals[0]
        if isinstance(v, int | float) and not isinstance(v, bool):
            return rule["below"] if float(v) < float(rule["at"]) else rule["above"]
        return rule["default"]
    want = _key(vals)
    for row in rule.get("table") or []:
        if _key(row["when"]) == want:
            return row["then"]
    return rule["default"]


def said(rule: dict) -> str:
    """The rule in words: "a lookup on event.data.plan (3 values)"."""
    k = rule.get("kind")
    if k == "always":
        return "always the same outcome"
    on = " and ".join(rule.get("fields") or [])
    if k == "threshold":
        return f"a threshold on {on} at {rule['at']:g}"
    return f"a lookup on {on} ({len(rule.get('table') or [])} values)"


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: python -m ergostat.ladder.draft.rule FILE.rule.json  (its input on standard input)", file=sys.stderr)
        return 2
    rule = json.loads(open(argv[0], encoding="utf-8").read())
    raw = sys.stdin.read()
    try:
        ctx = json.loads(raw) if raw.strip() else {}
    except ValueError:
        ctx = {}
    ctx = ctx if isinstance(ctx, dict) else {}
    for x in lines(decide(rule, ctx), item_of(ctx), fields(ctx)):
        print(json.dumps(x))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
