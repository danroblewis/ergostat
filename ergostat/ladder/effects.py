"""What a run makes, compared (docs/proposals/role-decomposition.md §2, *Agreement for work that is not one decision*;
the owner, 2026-12-01: "the same result on each item"; a draft agrees "when it passes the same checks as well").

A run's **effects** are its decision (``core.decision``: the outputs it commands, its verdict) and what else it makes:

- ``events``: the event lines it printed, ``{type, item, data, patch?, set?}`` (at most ``MOST_EVENTS``);
- ``drafts``: the changes it proposed (``propose`` lines: a materialization, a model change), as written (``MOST_DRAFTS``);
- ``actions``: the actions on the world it asked for, ``{action, args}`` (``MOST_ACTIONS``). A candidate in shadow asks
  none: ``ergostat act`` records its request as would-be (``WOULD``, a file the run is given) and takes nothing.

Each of the three is left out of a decision when it is empty, so a decision of outputs alone is what it was before.

Two runs' effects **agree** when their decisions agree (``core.agree``) and:

- **on each item** either touched, folded onto the item as it stood before the run (its events up to the run's start,
  the materialization's own fold, as ``materialization try`` folds), the same state and each field either changed equal (text
  trimmed, numbers within ``within``); an item only one of them touched disagrees. Kept per field
  (``MATERIALIZATION.FIELD``), which the readings say ("the title agreed 41 of 50");
- **each draft** of the incumbent's has one of the candidate's of the same kind that passes the same checks as well
  (its edit applies; the model it leaves has no more errors, and no more of check's findings, than the incumbent's
  leaves), and the candidate drafts no more than the incumbent;
- **the actions** asked are the same, by name and arguments.

The candidate's events are never recorded as events: they are data of its ``ladder.decided``, bounded, about the
role's object, never folded into the items they name."""

from __future__ import annotations

import json
import math
import os

from . import core

MOST_EVENTS = 50          # a decision's events kept (and compared)
MOST_DRAFTS = 3           # a decision's drafts kept (each checked by compiling the model it leaves)
MOST_ACTIONS = 20
MOST_ITEMS = 50           # items compared on one run
MOST_DATA = 2000          # characters of one event's data kept (larger: kept as cut, its size compared)
WOULD = "ERGOSTAT_LADDER_WOULD"     # the file a shadow run's would-be actions are written to (cli/gated.py cmd_act)


# ---- a run's effects

def _cut(r: dict) -> dict:
    """An event row with its data kept whole up to ``MOST_DATA`` characters, else said as cut."""
    n = len(json.dumps(r.get("data") or {}, default=str))
    return {**r, "data": {"cut": True, "size": n}} if n > MOST_DATA else r


def _row(obj: dict) -> dict | None:
    t = obj.get("event")
    if not isinstance(t, str) or not t:
        return None
    out = {"type": t, "item": obj.get("item") if isinstance(obj.get("item"), str) else None,
           "data": obj.get("data") if isinstance(obj.get("data"), dict) else {}}
    for k in ("patch", "set"):
        if obj.get(k) is not None:
            out[k] = obj[k]
    return out


def made(dec: dict, events=(), drafts=(), actions=()) -> dict:
    """A decision with what else the run made, each bounded, each left out when empty."""
    out = dict(dec)
    ev = [_cut(r) for r in events if r][:MOST_EVENTS]
    dr = [d for d in drafts if isinstance(d, dict)][:MOST_DRAFTS]
    ac = [{"action": str(a.get("action")), "args": {str(k): str(v) for k, v in (a.get("args") or {}).items()}}
          for a in actions if isinstance(a, dict) and a.get("action")][:MOST_ACTIONS]
    if ev:
        out["events"] = ev
    if dr:
        out["drafts"] = dr
    if ac:
        out["actions"] = ac
    return out


def of_lines(b, lines, item: str | None = None, actions=()) -> dict:
    """What a block's output lines would do, never done: its decision (``core.of_lines``), its event lines (about
    ``item`` when they name none, as a run on a leased item's are), its proposals, and the would-be ``actions``."""
    events, drafts = [], []
    for raw in lines:
        try:
            obj = json.loads(raw) if isinstance(raw, str) else raw
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        if "event" in obj:
            r = _row(obj)
            if r is not None:
                if r["item"] is None and item:
                    r["item"] = item
                events.append(r)
        elif "propose" in obj:
            drafts.append(obj["propose"])
    return made(core.of_lines(b, lines), events, drafts, actions)


def of_said(p, said, begun: dict | None = None) -> dict:
    """The incumbent's run's effects, from what its ``Said`` took: its commands and verdict, its event lines and
    proposals as it printed them, and the actions it asked for (the gate's record of its run)."""
    dec = core.decision(said.outs, said.verdict)
    asked = []
    run = getattr(said, "run_id", None)
    if run and begun is not None:
        try:
            from ..actions import record as rec
            asked = [{"action": a.get("action"), "args": a.get("args") or {}}
                     for a in sorted(rec.stored(p, since=float(begun["time"]) - 1.0).values(), key=lambda a: a["time"])
                     if a.get("run") == run]
        except Exception:                                   # (no actions: none asked)
            asked = []
    return made(dec, getattr(said, "made", ()), getattr(said, "drafts", ()), asked)


def would(path: str | None) -> list[dict]:
    """The would-be actions a shadow run wrote (``WOULD``), one JSON line each."""
    if not path or not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as fh:
        for ln in fh:
            try:
                x = json.loads(ln)
            except ValueError:
                continue
            if isinstance(x, dict) and x.get("action"):
                out.append(x)
    return out


# ---- comparing them

def _same(a, b, within: float, share: bool) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, int | float) and isinstance(b, int | float):
        x, y = float(a), float(b)
        if not (math.isfinite(x) and math.isfinite(y)):
            return x == y
        room = within * max(abs(x), abs(y)) if share else within
        return abs(x - y) <= room + 1e-9
    if isinstance(a, str) and isinstance(b, str):
        return a.strip() == b.strip()
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def _rows(rows: list[dict], at: float) -> list[dict]:
    """Event lines as the fold reads recorded events (ids and times of their own, never recorded)."""
    return [{"id": f"would-{i}", "seq": None, "time": at + i * 1e-6, "type": r["type"], "item": r.get("item"),
             "source": "ladder", "data": r.get("data") or {}, **{k: r[k] for k in ("patch", "set") if k in r}}
            for i, r in enumerate(rows)]


class Folder:
    """Items folded as they stood before a run (``before_seq``: the run's start), and with a side's events after."""

    def __init__(self, p, spec, before_seq: int | None, at: float):
        self.p, self.spec, self.before, self.at = p, spec, before_seq, at
        self._base: dict = {}
        self._kind: dict = {}

    def kind(self, item: str):
        if item not in self._kind:
            from ..spec import items as its
            self._kind[item] = its.materialization_holding(self.p.events, self.spec, item) if "/" in item else None
        return self._kind[item]

    def base(self, item: str) -> list[dict]:
        if item not in self._base:
            evs = []
            if "/" in item and not item.startswith("(no item)/"):
                from ..spec import items as its
                evs = [e for e in its.events_for(self.p.events, self.kind(item), item, spec=self.spec)
                       if self.before is None or (e.get("seq") is not None and int(e["seq"]) <= self.before)]
            self._base[item] = evs
        return self._base[item]

    def fold(self, item: str, rows: list[dict]) -> tuple[str | None, dict, str]:
        """(state, fields, the materialization's name or the event type) after ``rows``."""
        from ..spec import items as its
        k = self.kind(item)
        it = its.fold(item, self.base(item) + _rows(rows, self.at), k)
        return it.state, dict(it.fields), (k.name if k is not None else item.split("/", 1)[0])


def _by_item(rows: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for r in rows:
        key = r["item"] if isinstance(r.get("item"), str) and r["item"] else f"(no item)/{r['type']}"
        out.setdefault(key, []).append(r)
    return out


def compare_items(fold, inc: list[dict], cand: list[dict], within: float = 0.0, share: bool = False) -> dict:
    """Per item either side's events touch: ``{"items": [agreed, n], "fields": {NAME: [agreed, n]}, "differ":
    [{item, field, incumbent, candidate}]}``. ``fold(item, rows)`` → (state, fields, materialization)."""
    a, b = _by_item(inc), _by_item(cand)
    items = sorted(set(a) | set(b))[:MOST_ITEMS]
    agreed, fields, differ = 0, {}, []
    for it in items:
        if it not in a or it not in b:                      # an item only one of them touched disagrees
            differ.append({"item": it, "field": None, "incumbent": "touched" if it in a else "untouched",
                           "candidate": "touched" if it in b else "untouched"})
            continue
        s0, f0, kind = fold(it, [])
        sa, fa, _ = fold(it, a[it])
        sb, fb, _ = fold(it, b[it])
        ok = sa == sb
        if not ok:
            differ.append({"item": it, "field": "state", "incumbent": sa, "candidate": sb})
        if sa != s0 or sb != s0:                            # (the state counted as a field when either moved it)
            k = fields.setdefault(f"{kind}.state", [0, 0])
            k[0], k[1] = k[0] + (sa == sb), k[1] + 1
        written = {f for f in set(fa) | set(fb) if fa.get(f) != f0.get(f) or fb.get(f) != f0.get(f)}
        for f in sorted(written):
            same = _same(fa.get(f), fb.get(f), within, share)
            c = fields.setdefault(f"{kind}.{f}", [0, 0])
            c[0], c[1] = c[0] + same, c[1] + 1
            if not same:
                ok = False
                differ.append({"item": it, "field": f, "incumbent": fa.get(f), "candidate": fb.get(f)})
        agreed += ok
    return {"items": [agreed, len(items)], "fields": fields, "differ": differ[:10]}


def plain_fold(item: str, rows: list[dict]) -> tuple[str | None, dict, str]:
    """A fold with no record (a replay's): the events' data merged in order, the last event's type as its state."""
    f: dict = {}
    for r in rows:
        f.update(r.get("data") or {})
        if isinstance(r.get("set"), dict):
            f = dict(r["set"])
        if isinstance(r.get("patch"), dict):
            f.update(r["patch"])
    return (rows[-1]["type"] if rows else None), f, item.split("/", 1)[0]


def checks(p, spec, raw) -> dict:
    """The checks a draft passes: ``{"kind", "applies", "errors", "findings", "why"?}`` (the model it leaves compiled,
    with check's findings). The judge's replay and the reviewer are not run on a would-be draft: they wait for record
    time and spend AI."""
    from ..numbers import improve as im
    from ..numbers import trial as tr
    kind = str((raw or {}).get("kind") or "structure") if isinstance(raw, dict) else "?"
    try:
        es = im.edits(spec, (raw or {}).get("edit") if isinstance(raw, dict) else None)
        texts = tr.texts_after(es)
        _, problems = tr.compiled(p.model.path, texts, findings=True)
    except Exception as e:                              # noqa: BLE001  (one that cannot be tried: said)
        return {"kind": kind, "applies": False, "errors": None, "findings": None, "why": f"{type(e).__name__}: {e}"[:300]}
    errors = sum(1 for x in problems if x.level == "error")
    return {"kind": kind, "applies": True, "errors": errors, "findings": sum(1 for x in problems if x.level != "error")}


def as_well(mine: dict, theirs: dict) -> bool:
    """The candidate's draft (``theirs``) passes the incumbent's (``mine``) checks as well."""
    if not theirs.get("applies"):
        return not mine.get("applies")
    if not mine.get("applies"):
        return True
    return theirs["errors"] <= mine["errors"] and theirs["findings"] <= mine["findings"]


def compare_drafts(check, inc: list, cand: list) -> dict:
    """Each of the incumbent's drafts matched to one of the candidate's of the same kind passing its checks as well:
    ``{"drafts": [agreed, n], "checks": [...]}`` (n: the more of the two; a candidate drafting more disagrees)."""
    mine = [check(d) for d in inc]
    theirs = [check(d) for d in cand]
    free, agreed = list(range(len(theirs))), 0
    for m in mine:
        hit = next((j for j in free if theirs[j]["kind"] == m["kind"] and as_well(m, theirs[j])), None)
        if hit is not None:
            free.remove(hit)
            agreed += 1
    return {"drafts": [agreed, max(len(mine), len(theirs))], "checks": {"incumbent": mine, "candidate": theirs}}


def _acts(xs) -> list[str]:
    return sorted(json.dumps([a.get("action"), sorted((a.get("args") or {}).items())]) for a in xs or [])


def compare(inc: dict, cand: dict, fold=plain_fold, check=None, within: float = 0.0, share: bool = False
            ) -> tuple[bool, dict]:
    """Whether the candidate's effects agree with the incumbent's, and how: ``(agree, {"decision", "items", "fields",
    "drafts", "actions", "differ"})`` (each part present only when either side has it)."""
    out: dict = {"decision": core.agree(cand, inc, within, share)}
    ok = out["decision"]
    if inc.get("events") or cand.get("events"):
        got = compare_items(fold, inc.get("events") or [], cand.get("events") or [], within, share)
        out.update(got)
        ok = ok and got["items"][0] == got["items"][1]
    if inc.get("drafts") or cand.get("drafts"):
        got = compare_drafts(check or (lambda d: {"kind": str((d or {}).get("kind") or "structure"), "applies": True,
                                                  "errors": 0, "findings": 0}),
                             inc.get("drafts") or [], cand.get("drafts") or [])
        out.update(got)
        ok = ok and got["drafts"][0] == got["drafts"][1]
    if inc.get("actions") or cand.get("actions"):
        out["actions"] = _acts(inc.get("actions")) == _acts(cand.get("actions"))
        ok = ok and out["actions"]
    return bool(ok), out


def in_store(p, spec, inc: dict, cand: dict, before_seq: int | None, at: float, within: float = 0.0,
             share: bool = False) -> tuple[bool, dict]:
    """``compare`` with the items folded from the record as they stood before the run, and drafts checked on the
    model."""
    return compare(inc, cand, Folder(p, spec, before_seq, at).fold, lambda d: checks(p, spec, d), within, share)


def said(detail: dict | None) -> str:
    """The comparison in words: "3 of 4 items; ticket.title 1 of 2; drafts 1 of 1; actions differ"."""
    if not detail:
        return ""
    parts = []
    if "items" in detail:
        k, n = detail["items"]
        parts.append(f"{k} of {n} items")
        parts += [f"{f} {a} of {m}" for f, (a, m) in sorted(detail.get("fields", {}).items()) if a < m]
    if "drafts" in detail:
        parts.append(f"drafts {detail['drafts'][0]} of {detail['drafts'][1]}")
    if "actions" in detail:
        parts.append("the same actions" if detail["actions"] else "actions differ")
    return "; ".join(parts)
