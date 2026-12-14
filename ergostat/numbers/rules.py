"""The rule tier of the modelling subsystem (SPEC §12e): the cheapest tier, a program on the rule rung. For each request
it can answer (``requests.py``, ``tier: rule``), a mechanical change that is safe and certain, proposed like any
block's (checked on a scratch copy, judged, written as the judge's policy allows):

- **a stock's unit** (``no-unit``, a check finding it reads itself: ``unitless``), carried along its flows from the
  stocks they join, or, for a stock that counts the items of a materialization, that materialization's name in the plural, when exactly one
  unit is said;
- **a materialization's chain** (``materialization-not-chained``, coherence's note: items that move, and no stock counts their
  states): its stocks, flows, sensors and first-order equations drafted from the record's moves and stays
  (``chaindraft.draft``), one change the owner writes (it adds a chain: ``rewires``), or `accept: auto` does (``judge.owners``);
- **an arrival a chain it drafted does not carry** (``arrival-not-modelled``, coherence's, on a stock a model change
  wrote: ``requests.ON_DRAFTED``, the rule tier's alone): a flow from outside measured from the record's first events
  into the state (``entering: S, from: outside``), as ``chaindraft`` measures its own arrivals, with no equation; for
  items whose first event moved them on at once, the path the sensors count them on (``arrival``);
- **the goals on a chain it drafted** (``chain-without-goal``, once the chain is written): a few goals worth holding,
  each its own change with its setpoint suggested from the record (``chaindraft.goals``), the owner's to accept, edit
  or deny (a goal is control);
- **the materializations at the top level, grouped into systems** (``materialization-top-level``, raised for each materialization
  of the owner's at the top level while the model has more than one): one change a system, from the evidence that
  links them (a relation, a key they share, the same collector), the parts about them moved with them
  (``systemdraft.rule``); one whose evidence is weak goes to the AI tier, when it is on.

A queue's goal with a tolerance and a process nobody identified are control: held for the owner (``requests.OWNER``).

A kind's chain and the structure tests are answered by ergostat's own finders (``structural.py``), whose changes say
``rewires``. Each proposal cites the request's finding and every other finding it answers (worked out on the model it
leaves), so the requests it answers are all marked proposed. What it cannot answer is said, and the request goes to the
ai tier."""

from __future__ import annotations

from ..spec import craft
from ..spec.ir import Spec
from . import trial as tr
from . import yamledit as ye
from .requests import evidence_of

CONFIDENCE = 0.9
from .requests import RULE_OWN as OWN   # held for more record, never handed to the ai tier


class NoFix(Exception):
    """The rule tier has no change it is sure of: why."""


def _raw(kind: str, title: str, parts: list[str], edits: list[ye.Edit], r: dict, says: str, **more) -> dict:
    files = {}
    for e in edits:
        files.setdefault(e.file, []).append(e)
    merged = [ye.merge(xs).as_dict() for xs in files.values()]
    return {"kind": kind, "title": title[:200], "parts": parts, "edit": {"files": merged},
            "reasons": [{"says": says, "evidence": evidence_of(r)}], "confidence": CONFIDENCE, **more}


# ---- each rule

def unit(spec: Spec, r: dict) -> dict:
    name = r["about"].split(".", 1)[1]
    st = spec.stocks.get(name)
    if st is None:
        raise NoFix(f"no stock {name}")
    said = set()
    for f in spec.flows_of(name):
        for end in (f.source, f.target):
            u = (spec.stocks[end].unit or "").strip() if end and end != name and end in spec.stocks else ""
            if u:
                said.add(u)
        if f.unit and "/" in f.unit:
            said.add(f.unit.split("/")[0].strip())
    counts = {it["kind"] for s in st.sensors.values() if (it := s.items) and it.get("measure", "count") == "count"}
    measure = {it.get("measure") for s in st.sensors.values() if (it := s.items)}
    if not said and len(counts) == 1:
        said.add(craft.plural(next(iter(counts)).split(".")[-1]))
    if not said and measure & {"oldest", "age"}:
        said.add("hours")
    if len(said) != 1:
        raise NoFix(f"stock {name}: " + ("nothing says its unit (no stock it joins has one, and it counts no one kind)"
                                         if not said else f"its neighbours say {', '.join(sorted(said))}"))
    u = next(iter(said))
    from .improve import _set
    edits = _set(spec, {"part": f"stock.{name}", "set": {"unit": u}})
    how = "the kind it counts" if counts and u == craft.plural(next(iter(counts)).split(".")[-1]) else "the stocks its flows join"
    return _raw("unit", f"{name}: unit {u}", [f"stock.{name}"], edits, r, f"stock {name} has no unit; {how} say {u}")


def unitless(p) -> list[dict]:
    """The stocks check finds with no unit (a finding, no request: ``requests.CHECK_ONLY``), as the rule tier takes
    them, but those a change already cites (waiting, or decided: never proposed again, unless only superseded)."""
    from ..spec import read
    from ..spec.ir import template_made
    from . import proposals as pr
    from .requests import CHECK_ONLY, _citing
    _, problems = read(p.model.path, extremes=False)
    cites = _citing(pr.changes(p))
    return [{"id": f"{x.code}@{x.about}", "source": "check", "code": x.code, "about": x.about, "says": x.message,
             "tier": "rule", "check": True} for x in problems if x.code in CHECK_ONLY and not template_made(x.where)
            and not any(c["state"] not in ("superseded", "sent-back") for c in cites.get(f"finding:{x.code}@{x.about}", []))]


def _answered(p, spec: Spec, raw: dict, requests: list[dict]) -> list[dict]:
    """The other requests a change answers: check no longer finds them in the model it leaves."""
    from ..spec.findings import find
    try:
        edits = [ye.Edit.from_dict({k: v for k, v in d.items() if k != "diff"}) for d in raw["edit"]["files"]]
        after, errors = tr.compiled(p.model.path, ye.apply_together(edits))
    except (ye.EditError, tr.TrialError, KeyError):
        return []
    if errors:
        return []
    left = {f"{x.code}@{x.about}" for x in find(after, extremes=False)}
    return [r for r in requests if r.get('source') not in ('coherence', 'fit') and f"{r['code']}@{r['about']}" not in left]


def chain(p, spec: Spec, r: dict) -> dict:
    """A materialization's chain from its record (``chaindraft.draft``), citing the request."""
    from . import chaindraft as cd
    kind = str(r["about"]).removeprefix("materializations.")
    try:
        raw = cd.draft(p, spec, kind)
    except cd.NoChain as e:
        raise NoFix(str(e)) from None
    raw["reasons"][0]["evidence"] = evidence_of(r)
    return raw


def arrival(p, spec: Spec, r: dict) -> dict:
    """An arrival the chain modelling drafted does not carry (``arrival-not-modelled`` on one of its stocks), drawn as
    ``chaindraft`` draws its own: a flow from outside into the stock, measured by the record's first events into its
    state (``entering: S, from: outside``, so no move into S from another state is counted again), with no equation
    (arrivals are the world's). An item whose first event moved it on at once is counted by every sensor arriving in
    the materialization's first state and moving on: then what the chain lacks of that path is drawn (the arrival into the
    first state's stock, the flow from it), never a second arrival counting every move into S."""
    from ..spec import chains as ch
    from . import chaindraft as cd
    name = str(r["about"]).removeprefix("stock.")
    c = next((c for c in ch._kinds(spec).values() if name in c.stock_of.values()), None)
    if c is None or name not in spec.stocks:
        raise NoFix(f"stock {name} counts no materialization's state")
    kind = c.kind
    s = next(x for x, st in c.stock_of.items() if st == name)
    try:
        rec = cd.record_of(p, spec, kind)
    except cd.NoChain as e:
        raise NoFix(str(e)) from None
    raw = rec["raw"]
    word = cd.items_word(kind)
    taken = cd._taken(spec)
    system = getattr(spec.stocks[name], "system", None)
    so = c.stock_of
    flows: list[list[str]] = []
    said: list[str] = []

    def into(a: str | None, b: str) -> bool:          # a flow of the chain already counts the move a → b
        return any(f.target == so.get(b) and f.source == (so.get(a) if a else None) for f in spec.flows.values())

    def flow(a: str | None, b: str, n: int) -> None:
        fname = cd._free(f"{word}-arrived-{b}" if a is None else f"{word}-{a}-to-{b}", taken)
        lines = [f"  {fname}:"] + ([f"    from: {so[a]}"] if a else []) + [f"    to: {so[b]}"] + \
            ([f"    system: {system}"] if system else []) + \
            ["    description: " + (f"{word} arriving in {b}, from outside the boundary" if a is None
                                    else f"{word} moving from {a} to {b}")] + \
            ([f"    driven-by: +stock.{so[a]}"] if a else []) + \
            [f"    sensor: {{materialization: {kind}, entering: {b}, from: {a or 'outside'}}}"]
        flows.append(lines)
        said.append(f"flow {fname} " + (f"from outside to {so[b]}: {n} item{'s' if n != 1 else ''} of {kind} whose first "
                                        f"event puts {'it' if n == 1 else 'them'} in {b}" if a is None else
                                        f"from {so[a]} to {so[b]}: {n} move{'s' if n != 1 else ''} of {kind} from {a} to {b}"))
    if raw.get((None, s)):
        flow(None, s, raw[(None, s)])
    else:
        first = next((x for x in c.order if x in so), None)
        if first is None or first == s or not raw.get((None, first)):
            raise NoFix(f"the record has no item of {kind} whose first event puts it in {s}, nor one arriving in "
                        f"{first or 'a state with a stock'} and moving on: nothing to measure an arrival by")
        if not into(None, first):
            flow(None, first, raw[(None, first)])
        if not into(first, s) and raw.get((first, s)):
            flow(first, s, raw[(first, s)])
        if not flows:
            raise NoFix(f"the chain already carries {kind}'s items arriving in {first} and moving on to {s}: the "
                        f"record's first events into {s} are those moves")
    edits = cd._section_edits(cd._file(spec, spec.items[kind]), {"flows": flows})
    parts = [f"flow.{x[0].strip().rstrip(':')}" for x in flows]
    return _raw("structure", f"{name}: arrivals from outside, measured from the record's first events",
                parts, edits, r, f"stock {name}: the chain modelling drafted does not start where the record does: "
                + "; ".join(said))


def goals(p, spec: Spec, r: dict) -> list[dict]:
    """The goals worth holding on a chain modelling drafted (``chaindraft.goals``), each citing the request."""
    from . import chaindraft as cd
    kind = str(r["about"]).removeprefix("materializations.")
    try:
        got = cd.goals(p, spec, kind)
    except cd.NoChain as e:
        raise NoFix(str(e)) from None
    if not got:
        raise NoFix(f"the record says nothing yet to suggest a setpoint on {kind}'s chain from")
    for raw in got:
        raw["reasons"][0]["evidence"] = evidence_of(r)
    return got


def propose(p, requests: list[dict], most: int = 8) -> tuple[list[tuple[dict, dict]], list[tuple[dict, str]]]:
    """What the rule tier proposes for these requests (each ``(request, propose)``), at most ``most``, and the ones it
    has no change for (``(request, why)``). A proposal that answers several requests cites them all, and is made once.
    A rule may answer one request with several changes (the goals on a chain: one each, for the owner to pick)."""
    spec: Spec = p.model.spec
    rules = {"no-unit": unit, "materialization-not-chained": lambda s, r: chain(p, s, r),
             "chain-without-goal": lambda s, r: goals(p, s, r),
             "arrival-not-modelled": lambda s, r: arrival(p, s, r)}
    made, none, covered = [], [], set()
    from . import systemdraft as sd                 # the materializations at the top level: grouped all at once, one change
    tops = [r for r in requests if r.get("code") == sd.CODE]   # a system (systemdraft.rule)
    if tops:
        from .requests import ai_tier
        try:
            got, left = sd.rule(p, spec, tops, ai=ai_tier(spec), most=most)
        except Exception as e:                      # a grouping that cannot be worked out here says why
            got, left = [], [(r, f"{type(e).__name__}: {e}") for r in tops]
        made += got
        none += left
        covered |= {r["id"] for r in tops}
    for r in sorted(requests, key=lambda r: r.get("raised") or 0.0):
        if r["id"] in covered:
            continue
        if len(made) >= most:
            break
        try:
            rule = rules.get(r["code"])
            if rule is None:
                raise NoFix(f"{r['code']}: the rule tier has no rule for it")
            raw = rule(spec, r)
        except NoFix as e:
            none.append((r, str(e)))
            continue
        except Exception as e:                      # a rule that cannot be applied here says why, and the next goes on
            none.append((r, f"{type(e).__name__}: {e}"))
            continue
        covered.add(r["id"])
        if isinstance(raw, list):                   # several changes for one request: each its own, none cross-cited
            made += [(r, x) for x in raw]
            continue
        more = [x for x in _answered(p, spec, raw, requests) if x["id"] != r["id"]]
        for x in more:
            raw["reasons"].append({"says": f"it also answers {x['code']} on {x['about']}", "evidence": evidence_of(x)})
            covered.add(x["id"])
        made.append((r, raw))
    return made, none
