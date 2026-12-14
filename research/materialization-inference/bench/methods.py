"""Methods the benchmark can score. A method is a function

    method(events: list[dict], apply_to: list[dict] | None = None) -> list[materialization]

``events`` are ergostat events (``id``, ``time``, ``type``, ``source``, ``item``, ``causedby``, ``data``) in record
order: the only thing it may infer from. ``apply_to`` (None: ``events`` themselves) are the events it labels with what
it inferred: under the time split, the events after T, which it must not learn from. A materialization is scorer.py's
(``members``: event id -> {object id: state after it}; ``finished``; ``key``; ``attributes``).

Any ``module:function`` can be named to bench.py ``--method``. Here:

- ``modelling2``: ergostat's own inference (ergostat/numbers/projinfer) as the modelling2 template runs it
  (ergostat/library/run/modelling2.py, as research/materialization-inference/score2.py drives it): the events folded in
  chunks into the store's counters and bounded sample; after each chunk, when a family is due, the key search, the
  candidates drafted and validated. The validated candidates are compiled as one model (a draft that does not compile
  with the others is dropped) and every event of ``apply_to`` is folded by them as ergostat folds its record
  (spec.workbench.fold_all): its materialization, its object, the object's state after it. The finished states are the ones
  ergostat itself gives a materialization that declares none (spec.finished.finish_of: the states no object left), from the
  fold of ``events``. Needs ergostat importable (``uv run``).
- ``blob``: a floor: every (source, type) one materialization, every event its own object.
"""

from __future__ import annotations

import sys
import tempfile
import textwrap
import time
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def blob(events: list[dict], apply_to: list[dict] | None = None) -> list[dict]:
    fams = defaultdict(dict)
    for e in apply_to if apply_to is not None else events:
        fams[(e.get("source"), e.get("type"))][e["id"]] = {e["id"]: None}
    return [{"name": f"{s}/{t}", "members": m} for (s, t), m in fams.items()]


def modelling2(events: list[dict], apply_to: list[dict] | None = None, chunk: int = 5000, fitness: float = 0.95,
               log=None, front: str | None = None) -> list[dict]:
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from ergostat import model as mdl
    from ergostat.library.run import modelling2 as m2
    from ergostat.numbers.projinfer import store as st
    from ergostat.spec import finished as fin
    from ergostat.spec import workbench as wb
    from ergostat.store import Project

    say = log or (lambda *a: None)
    apply_to = events if apply_to is None else apply_to
    with tempfile.TemporaryDirectory(prefix="projbench-") as tmp:
        out = Path(tmp)
        (out / "ergostat.yaml").write_text("name: projbench\n")
        (out / "state").mkdir()
        p = Project(mdl.load(out), out / "state")      # (its record in the temporary folder, never ~/.ergostat)
        db = out / "infer.db"
        t0 = time.perf_counter()
        searches = 0
        for i in range(0, len(events), chunk):
            part = [{**e, "seq": i + n + 1} for n, e in enumerate(events[i:i + chunk])]
            st.fold(p, events=part, path=db)
            with st.opened(p, db) as c:
                due = st.families_due(c)
            if due:
                m2.search(None, db, front=front)
                m2.draft_candidates(p, db)
                m2.validate_all(p, fitness, most=1000, path=db)
                searches += 1
        with st.opened(p, db) as c:
            cands = st.meta(c, "candidates", {})
        say(f"modelling2: {len(events)} events, {searches} key searches, {len(cands)} candidates "
            f"({time.perf_counter() - t0:.1f}s)")
        ok = [x for x in cands.values() if x["state"] in ("validated", "written") and x.get("yaml")]
        spec, names = _compile(out, ok, mdl)
        say(f"modelling2: {len(names)} of {len(ok)} validated candidates compile together")
        by_fam = _families(apply_to)
        train_fam = by_fam if apply_to is events else _families(events)
        materializations = []
        for x in ok:
            if x["name"] not in names:
                continue
            kind = spec.items[x["name"]]
            fams = [tuple(f) for f in x.get("families") or []]
            mine = _of(by_fam, fams)
            members = _fold(wb, kind, mine)
            left: set = set()
            for it in _items(wb, kind, _of(train_fam, fams)):
                left |= {m["from"] for m in it.moves if m.get("from")}
            f = fin.finish_of(spec, x["name"], left)
            materializations.append({"name": x["name"], "members": members, "finished": [] if f["lives_on"] else f["finished"],
                                "key": x.get("key"), "attributes": x.get("fields"), "states": list(kind.states)})
        return materializations


def _compile(out: Path, ok: list, mdl):
    """The candidates as one model; those that break it left out, one at a time."""
    keep = list(ok)
    for _ in range(len(ok) + 1):
        body = "name: projbench\nmaterializations:\n" + "".join(
            f"  {x['name']}:\n" + textwrap.indent(x["yaml"], "    ") for x in keep)
        (out / "ergostat.yaml").write_text(body)
        m = mdl.load(out)
        errs = [e for e in m.problems if e.level == "error"]
        if not errs:
            return m.spec, {x["name"] for x in keep}
        bad = next((x for x in keep if any(f"materialization {x['name']}" in str(e) or f"{x['name']}." in str(e) for e in errs)),
                   keep[-1] if keep else None)
        if bad is None:
            break
        keep.remove(bad)
    (out / "ergostat.yaml").write_text("name: projbench\n")
    return mdl.load(out).spec, set()


def _families(evs: list[dict]) -> dict:
    by = defaultdict(list)
    for e in evs:
        by[(e.get("source"), e.get("type"))].append(e)
    return by


def _of(by_fam: dict, fams: list) -> list[dict]:
    evs = [e for f in fams for e in by_fam.get(f, ())]
    evs.sort(key=lambda e: (e.get("time") or 0.0))
    return evs


def _items(wb, kind, evs):
    try:
        items, *_ = wb.fold_all(kind, evs)
    except Exception:                                   # noqa: BLE001  (a draft that cannot fold scores nothing)
        return []
    return list(items.values())


def _fold(wb, kind, evs: list[dict]) -> dict:
    """event id -> {object key: its state after the event}."""
    try:
        items, by_key, *_ = wb.fold_all(kind, evs)
    except Exception:                                   # noqa: BLE001
        return {}
    members: dict = {}
    for k, es in by_key.items():
        it = items.get(k)
        moved = {m["event"]: m["to"] for m in (it.moves if it is not None else [])}
        state = None
        for e in sorted(es, key=lambda e: (e.get("time") or 0.0)):
            if e["id"] in moved:
                state = moved[e["id"]]
            members.setdefault(e["id"], {})[str(k)] = state
    return members


METHODS = {"modelling2": modelling2, "blob": blob}
