"""Materializations grouped into systems (SPEC §12e, *Materializations grouped into systems*): the rule tier's answer to
``materialization-top-level``, a program (invariant 5: the lowest rung that does the job), the AI tier's brief when its
evidence is weak, the judge's rule for a grouping, and where a newly drafted materialization is placed.

**The request.** A materialization the owner's model defines at the top level, while the model has more than one materialization
of its own (one alone needs no system), is a request (``requests.gather``, source ``systems``), its tier the rule.

**The evidence** that two materializations belong together, strongest first (``links``):

1. a declared relation between them (``relations:``: one names the other's items);
2. a key field they share by name and value (``instance_id`` on an instance and on its volume), or a field of one
   whose values name the other's items; *followed* when the items of one first appear after the other's of the same
   value (the events about one followed by events about the other for the same key). Read from the item index, the
   newest ``SAMPLE`` items of each, never the record;
3. the same source (the collector, ``source == 'k8s-feed'``) in their queries.

**A system's size is its materializations and its stocks as they are** (``stocks_of``: those counting its materializations;
none for one no stock counts: a materialization gets a chain only once a goal reads it, docs/proposals/associations.md
section 5, so none is expected). A **leaf** holds ``LEAF`` materializations and ``LEAF_STOCKS`` stocks at most (``fits``).

**The rule** (``group``): a materialization already in a system is never moved; one linked to it joins that leaf while it
fits. The rest fall into **families**, the materializations every link joins (a collector's all together). A family that
fits a leaf is one system; a larger one a **parent with subsystems** (``within:``), its leaves joined strongest link
first while each fits, none left out (a materialization no relation or key ties in is a subsystem of its own; with the AI
tier on, it is **weak**, the tier's to place: ``brief``, ``ask``).

**Names**, in the model's words (``name_of``): a leaf for its items, or the system a member's chain made (reused); a
parent for the collector most of its materializations come from (``k8s-feed`` → ``k8s``). Never "group" or "feed".

**One change per family** (``change``): each new system's entry (a description in words: what it holds and why these
belong together), ``within:`` its parent, each materialization's ``system:`` (its leaf), and the parts about them that sit
at the top level (their chains' stocks, flows, auxiliaries, parameters and goals) moved with them; a member's own chain
system is folded into its leaf, its entry taken out.

**Judged** (``judged``) on what it is: the model it leaves compiles, check finds nothing new, its dynamics are the same
part for part (moving a part between systems changes no equation, flow or sensor: the replay and the fit are the
same), and, at each level, no system it makes or fills crosses more than it holds (the redesigner's own scoring,
``scorecard.systems``, over the edges of *What a system contains*, materializations included)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from ..spec.ir import Spec, template_made
from . import yamledit as ye

CODE = "materialization-top-level"
SOURCE = "systems"
MOST = 5                   # materializations the AI tier may put in one system, at most
LEAF = 2                   # materializations in a leaf system, at most (the owner, 2026-12-01: "most systems only need 1 or 2")
LEAF_STOCKS = 10           # stocks in a leaf system, at most: past that, subsystems
SAMPLE = 400               # items read of each materialization for the shared keys (the newest)
STRENGTH = {"relation": 4, "key": 3, "source": 1}
GENERIC = {"state", "status", "name", "title", "description", "type", "kind", "time", "created", "updated", "at",
           "reason", "message", "text", "body", "summary", "region", "account", "source", "detail", "count", "n",
           "phase", "result", "priority", "severity", "level", "version", "image", "plan", "namespace", "cluster",
           "zone", "availability_zone", "az", "url", "comment", "tags", "labels", "subject", "channel", "duration"}
SUFFIXES = ("-feed", "-collector", "-stream", "-webhook", "-events", "-feeds", "_feed", "-collect")
NAME = re.compile(r"^[a-z][a-z0-9-]*$")


class NoGrouping(Exception):
    """Nothing the rule tier is sure of: why."""


# ---- the materializations

def mine(spec: Spec) -> list[str]:
    """The owner's own materializations, in the model's order: not ergostat's, nor a template's."""
    return [k for k, kd in spec.items.items() if not k.startswith("ergostat.") and kd.where is not None
            and not template_made(kd.where)]


def top_level(spec: Spec) -> list[str]:
    """The materializations defined at the top level while the model has more than one of its own: each a request."""
    ks = mine(spec)
    return [k for k in ks if not spec.items[k].system] if len(ks) > 1 else []


def sources(kd) -> list[str]:
    """The sources (collectors) its query names: ``source == 'k8s-feed'``, ``source in ['a', 'b']``."""
    text = str(getattr(kd.query, "text", "") or "")
    out = re.findall(r"""\bsource\s*==\s*['"]([^'"]+)['"]""", text)
    for m in re.finditer(r"""\bsource\s+in\s*[\[(]([^\])]*)[\])]""", text):
        out += re.findall(r"""['"]([^'"]+)['"]""", m.group(1))
    return list(dict.fromkeys(out))


KEYLIKE = re.compile(r"(^|[_-])(id|ids|arn|run|number|no|key|ref)$|_id$|Id$")


def _ident(v, name: str = "") -> str | None:
    """A value that may identify something: a string with a digit, a dash, a colon or a slash, three characters or
    more; or a number past 9 in a field whose name says it is a key (``run``, ``organization_id``): never a count, nor a
    word every item has."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int):
        return str(v) if v > 9 and KEYLIKE.search(name) else None
    if isinstance(v, str) and 3 <= len(v) <= 200 and re.search(r"[0-9:/_-]", v) and not re.search(r"\s", v):
        return v
    return None


def _word(v, name: str = "") -> str | None:
    """A value that may name an item: an identifying one, or a short word without spaces (``web``, a deployment's
    name), held to a share of the field's values naming the other's items (``links``)."""
    got = _ident(v, name)
    if got is not None:
        return got
    return v if isinstance(v, str) and 2 <= len(v) <= 100 and not re.search(r"\s", v) else None


NAMES_SHARE = 0.5          # a field names another's items when at least this share of its values are their ids


def facts(p, spec: Spec, names: list[str], most: int = SAMPLE) -> dict[str, dict]:
    """What the item index holds of each materialization, its newest ``most`` items: each field's identifying values (and
    when each first appeared), its items' ids and their last segment. Never a read of the record."""
    out = {k: {"fields": {}, "first": {}, "ids": {}, "words": {}} for k in names}
    try:
        from ..spec.itemindex import index_for
        ix = index_for(p.events, spec, False)
    except Exception:                                 # no index to read: nothing shared is known
        ix = None
    if ix is None:
        return out
    for k in names:
        try:
            with ix.lock:
                items = ix.items(k, n=most, moves=False)
        except Exception:
            continue
        f, first, ids, words = out[k]["fields"], out[k]["first"], out[k]["ids"], out[k]["words"]
        for it in items:
            t = float(it.first or 0.0)
            ids[it.id] = t
            ids[it.id.rsplit("/", 1)[-1]] = t
            for name, v in (it.fields or {}).items():
                if name in GENERIC or name.startswith("_"):
                    continue
                for x in (v if isinstance(v, list) else [v]):
                    w = _word(x, name)
                    if w is not None:
                        words.setdefault(name, set()).add(w)
                    s = _ident(x, name)
                    if s is None:
                        continue
                    f.setdefault(name, set()).add(s)
                    key = (name, s)
                    first[key] = min(first.get(key, t), t)
    return out


def links(p, spec: Spec, names: list[str], known: dict | None = None) -> list[dict]:
    """The evidence between these materializations, each ``{a, b, how, strength, n, says}``, strongest first."""
    known = known if known is not None else facts(p, spec, names)
    out: dict[tuple, dict] = {}

    def put(a: str, b: str, how: str, n: int, says: str) -> None:
        key = (*sorted((a, b)), how)
        if key not in out or n > out[key]["n"]:
            out[key] = {"a": a, "b": b, "how": how, "strength": STRENGTH[how], "n": n, "says": says}
    named = set(names)
    for k in names:
        for rel in spec.items[k].relations.values():
            for q in rel.kinds:
                if q != k and q in named:
                    put(k, q, "relation", 1, f"materialization {k}'s relation {rel.name} names {q}'s items")
    for i, a in enumerate(names):
        fa = known.get(a, {})
        for b in names[i + 1:]:
            fb = known.get(b, {})
            best = None
            for name in set(fa.get("fields", {})) & set(fb.get("fields", {})):
                shared = fa["fields"][name] & fb["fields"][name]
                if shared and (best is None or len(shared) > best[0]):
                    ta = min(fa["first"][(name, v)] for v in shared)
                    tb = min(fb["first"][(name, v)] for v in shared)
                    first, then = (a, b) if ta <= tb else (b, a)
                    best = (len(shared), f"{a} and {b} share {name} ({len(shared)} value{'s' * (len(shared) != 1)}"
                            f" in common, e.g. {sorted(shared)[0]}), {first}'s events first and {then}'s after")
            for x, y in ((a, b), (b, a)):                # a field of x whose values name y's items
                fx, iy = known.get(x, {}).get("words", {}), known.get(y, {}).get("ids", {})
                for name, vals in fx.items():
                    hit = vals & set(iy)
                    if len(hit) < 2 or len(hit) < NAMES_SHARE * len(vals):
                        continue                         # a value or two in common by chance: not a key
                    if hit and (best is None or len(hit) >= best[0]):
                        best = (len(hit), f"{x}'s {name} names {y}'s items ({len(hit)} of them, e.g. {sorted(hit)[0]})")
            if best is not None:
                put(a, b, "key", best[0], best[1])
    by: dict[str, list[str]] = {}
    for k in names:
        for s in sources(spec.items[k]):
            by.setdefault(s, []).append(k)
    for s, ks in by.items():
        for i, a in enumerate(ks):
            for b in ks[i + 1:]:
                put(a, b, "source", len(ks), f"{a} and {b} both read the events of {s}")
    order = {k: i for i, k in enumerate(names)}
    return sorted(out.values(), key=lambda x: (-x["strength"], -x["n"] if x["how"] != "source" else 0,
                                               order[x["a"]], order[x["b"]]))


# ---- the grouping

def chain_parts(spec: Spec, k: str) -> dict[str, list[str]]:
    """The parts about materialization ``k``: the stocks, flows and auxiliaries whose sensors count it, the flows between
    those stocks, the parameters only their equations name, and the goals holding any of them. ``{"stocks": [...]}``."""
    def counts(x) -> bool:
        return any((s.items or {}).get("kind") == k for s in x.sensors.values())
    stocks = [n for n, x in spec.stocks.items() if counts(x)]
    flows = [n for n, f in spec.flows.items() if counts(f) or (f.source in stocks) or (f.target in stocks)]
    aux = [n for n, a in spec.auxiliaries.items() if counts(a)]
    mine_ = {f"flow.{n}" for n in flows} | {f"auxiliary.{n}" for n in aux}
    from .proposals import users_of
    params = [n for n in spec.parameters if (u := users_of(spec, n)) and set(u) <= mine_]
    held = {f"stock.{n}" for n in stocks} | mine_
    goals = [n for n, g in spec.goals.items() if f"{g.of.kind}.{g.of.name}" in held]
    return {"stocks": stocks, "flows": flows, "auxiliaries": aux, "parameters": params, "goals": goals}


TABLES = (("stock", "stocks"), ("flow", "flows"), ("auxiliary", "auxiliaries"), ("parameter", "parameters"),
          ("goal", "goals"))


def _defined_in(spec: Spec, system: str) -> list[str]:
    out = [f"{k}.{n}" for k, t in TABLES for n, x in getattr(spec, t).items() if getattr(x, "system", None) == system]
    out += [f"block.{n}" for n, b in spec.blocks.items() if getattr(b, "system", None) == system and not b.implied]
    out += [f"items.{n}" for n, kd in spec.items.items() if kd.system == system]
    return out


def chain_system(spec: Spec, k: str) -> str | None:
    """The system a materialization's chain made (chaindraft's, named for its items): one that holds that materialization's
    parts and nothing else. None when there is none."""
    parts = chain_parts(spec, k)
    homes = {getattr(getattr(spec, t)[n], "system", None) for _, t in TABLES for n in parts[t]}
    for s in sorted(h for h in homes if h):
        inside = _defined_in(spec, s)
        about = {f"{kind}.{n}" for kind, t in TABLES for n in parts[t]}
        if inside and set(inside) <= about and not spec.within.get(s) and not spec.subsystems(s):
            return s
    return None


def stocks_of(spec: Spec, k: str) -> int:
    """A materialization's size in stocks: the stocks that count it, as they are (none before a goal asks for its chain:
    more materializations are more entities and links, not more dynamics)."""
    return len(chain_parts(spec, k)["stocks"])


def fits(spec: Spec, members: list[str], plus: int = 0) -> bool:
    """Whether materializations fit one leaf system: at most ``LEAF`` of them, at most ``LEAF_STOCKS`` stocks."""
    return len(members) <= LEAF and sum(stocks_of(spec, k) for k in members) + plus <= LEAF_STOCKS


class _Union:
    def __init__(self, ks):
        self.up = {k: k for k in ks}

    def root(self, x):
        while self.up[x] != x:
            self.up[x] = self.up[self.up[x]]
            x = self.up[x]
        return x

    def members(self, x, ks):
        r = self.root(x)
        return [k for k in ks if self.root(k) == r]

    def join(self, a, b):
        self.up[self.root(b)] = self.root(a)


def _hub(members: list[str], inner: list[dict], ks: list[str]) -> str:
    weight = {x: sum(y["strength"] for y in inner if x in (y["a"], y["b"])) for x in members}
    return max(members, key=lambda x: (weight[x], -ks.index(x)))


def _inner(every: list[dict], members) -> list[dict]:
    ms = set(members)
    got = [x for x in every if x["how"] != "source" and {x["a"], x["b"]} <= ms]
    return got + [x for x in every if x["how"] == "source" and {x["a"], x["b"]} <= ms
                  and not any({y["a"], y["b"]} == {x["a"], x["b"]} for y in got)]


def group(p, spec: Spec, ai: bool = False, known: dict | None = None) -> dict:
    """The rule's systems for the top-level materializations: ``{"groups": [...], "weak": [...]}``. Each group is one
    change: a materialization joining a system the model has (``joins``), or a **family** (the materializations every link joins,
    a collector's all together) as one leaf system, or, when it is larger than a leaf holds (``LEAF`` materializations,
    ``LEAF_STOCKS`` stocks), a parent system whose subsystems are its leaves, the strongest links together (never a
    materialization left out of its family: a materialization no key or relation ties into a leaf is a leaf of its own there).
    ``weak``: a family's materializations only a collector ties to it, the family larger than a leaf (which leaf is a guess:
    the AI tier's, when ``ai``)."""
    top = top_level(spec)
    if not top:
        return {"groups": [], "weak": []}
    ks = mine(spec)
    every = links(p, spec, ks, known)
    groups, used = [], set()
    for x in every:                                   # linked to a system the model has: joined, where it fits
        if x["how"] == "source":
            continue
        for a, b in ((x["a"], x["b"]), (x["b"], x["a"])):
            if a in top and a not in used and b not in top and spec.items[b].system:
                s = spec.items[b].system
                there = [k for k in ks if spec.items[k].system == s]
                pending = [g for g in groups if g["joins"] == s]
                extra = [m for g in pending for m in g["new"]]
                if fits(spec, there + extra + [a]):
                    if pending:
                        pending[0]["new"].append(a)
                        pending[0]["members"].append(a)
                        pending[0]["links"].append(x)
                    else:
                        groups.append({"members": there + [a], "new": [a], "joins": s, "hub": b,
                                       "links": [x], "leaves": [], "weak": False})
                    used.add(a)
    rest = [k for k in top if k not in used]
    u = _Union(rest)
    for x in every:                                   # the families: every link among the rest, no size bound
        if x["a"] in u.up and x["b"] in u.up:
            u.join(x["a"], x["b"])
    weak: list[str] = []
    seen: set[str] = set()
    for k in rest:
        r = u.root(k)
        if r in seen:
            continue
        seen.add(r)
        fam = u.members(k, rest)
        inner = _inner(every, fam)
        hub = _hub(fam, inner, ks)
        if fits(spec, fam):
            groups.append({"members": fam, "new": fam, "joins": None, "hub": hub, "links": inner, "leaves": [],
                           "weak": False, "outside": [x for x in every if x["how"] != "source"
                                                      and len({x["a"], x["b"]} & set(fam)) == 1]})
            continue
        lu = _Union(fam)                              # its leaves: the strongest links first, while a leaf holds them
        tied: set[str] = set()
        for x in inner:
            if x["how"] == "source":
                continue
            tied |= {x["a"], x["b"]}
            ra, rb = lu.root(x["a"]), lu.root(x["b"])
            if ra != rb and fits(spec, lu.members(ra, fam) + lu.members(rb, fam)):
                lu.join(ra, rb)
        loose = [m for m in fam if m not in tied]     # only a collector ties it in: which leaf is a guess
        if ai and loose:
            weak += loose
        leaves, lseen = [], set()
        for m in fam:
            if m in weak or lu.root(m) in lseen:
                continue
            lseen.add(lu.root(m))
            ms = lu.members(m, fam)
            li = _inner(every, ms)
            leaves.append({"members": ms, "new": ms, "hub": _hub(ms, li, ks), "links": li,
                           "weak": m in loose and not ai})
        if not leaves:
            continue
        placed = [m for lf in leaves for m in lf["members"]]
        inner = _inner(every, placed)
        if len(leaves) == 1:                          # (the rest went to the AI tier): one leaf, no parent
            lf = leaves[0]
            groups.append({**lf, "joins": None, "leaves": [], "outside": []})
            continue
        groups.append({"members": placed, "new": placed, "joins": None, "hub": _hub(placed, inner, ks),
                       "links": inner, "leaves": leaves, "weak": False})
    return {"groups": groups, "weak": weak}


def _taken(spec: Spec) -> set[str]:
    from ..spec.routes import DEFAULTS, RESERVED
    return set(spec.items) | set(spec.systems) | set(spec.dashboards or {}) | set(DEFAULTS) | set(RESERVED) | \
        {"events", "query", "inbox"}


def word_of(source: str) -> str | None:
    """A collector's name as a system's: its ``-feed`` (or ``-collector``, ``-stream``, ...) taken off."""
    w = source.lower()
    for s in SUFFIXES:
        if w.endswith(s) and len(w) > len(s):
            w = w[: -len(s)]
            break
    w = re.sub(r"[^a-z0-9-]+", "-", w).strip("-")
    return w if NAME.match(w) and w not in ("feed", "group", "events") else None


def leaf_name(spec: Spec, g: dict, taken: set[str]) -> tuple[str, str | None, str]:
    """A leaf system's name: ``(name, reused, why)``: the system a member's chain made (reused), else its hub's items."""
    from .chaindraft import _free, items_word
    chains = {k: s for k in g["members"] if (s := chain_system(spec, k))}
    pick = chains.get(g["hub"]) or next((chains[k] for k in g["members"] if k in chains), None)
    if pick:
        return pick, pick, f"system {pick} holds {next(k for k, s in chains.items() if s == pick)}'s chain already"
    w = _free(items_word(g["hub"]), taken)
    return w, None, f"named for the items of {g['hub']}" + (", the materialization the other is linked to" if len(g["members"]) > 1 else "")


def parent_name(spec: Spec, g: dict, leaves: list[str], taken: set[str]) -> tuple[str, str]:
    """A parent's name, for what its children share: the collector most of its materializations come from (``k8s-feed`` →
    ``k8s``), else its first two children's names together."""
    from collections import Counter

    from .chaindraft import _free
    c = Counter(s for k in g["members"] for s in sources(spec.items[k]))
    for s, n in c.most_common(1):
        w = word_of(s)
        if n * 2 >= len(g["members"]) and w and w not in taken:
            taken.add(w)
            return w, f"named for the collector most of its materializations come from ({s}: {n} of {len(g['members'])})"
    w = _free("-and-".join(leaves[:2]), taken)
    return w, "named for its first two subsystems: no collector is shared by most of its materializations"


def name_of(spec: Spec, g: dict, taken: set[str]) -> tuple[str, str | None, str]:
    """A group's (top) system: one it joins, a leaf's name, or a parent's (naming its leaves too: ``system`` on each)."""
    if g.get("joins"):
        return g["joins"], g["joins"], f"it joins system {g['joins']}, where {', '.join(x for x in g['members'] if x not in g['new'])} already are"
    if not g.get("leaves"):
        return leaf_name(spec, g, taken)
    for lf in g["leaves"]:
        lf["system"], lf["reused"], lf["named"] = leaf_name(spec, lf, taken)
    name, why = parent_name(spec, g, [lf["system"] for lf in g["leaves"]], taken)
    return name, None, why


# ---- the change

def _system_line(spec: Spec, name: str) -> tuple[Path, int] | None:
    """Where a system's ``systems:`` entry is written: its file and the line its name is on."""
    for f in spec.files:
        path = Path(f)
        try:
            ls = ye.lines_of(path)
        except OSError:
            continue
        start = next((i for i, s in enumerate(ls) if re.match(r"^systems\s*:\s*(#.*)?$", s)), None)
        if start is None:
            continue
        for i in range(start + 1, len(ls)):
            s = ls[i]
            if s.strip() and not s.startswith((" ", "#")):
                break
            if re.match(rf"^\s+{re.escape(name)}\s*:", s):
                return path, i + 1
    return None


def describe(spec: Spec, g: dict, system: str) -> str:
    """A system's description, in words: what it holds and why these belong together. A parent's: its subsystems
    and what joins them."""
    from .chaindraft import items_word
    if g.get("leaves"):
        names = [lf["system"] for lf in g["leaves"]]
        held = (f"{', '.join(names[:-1])} and {names[-1]}: {len(g['members'])} materializations "
                f"({', '.join(g['members'])}), more than one system holds ({LEAF} materializations, about {LEAF_STOCKS} "
                f"stocks), as {len(names)} subsystems")
        across = [x for x in g["links"] if not any({x["a"], x["b"]} <= set(lf["members"]) for lf in g["leaves"])]
        return held + ("; together because " + "; ".join(x["says"] for x in across[:3]) if across else "")
    ms = g["members"]
    words = [items_word(k) for k in ms]
    what = (words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1])
    held = f"the {what}: materialization{'s' * (len(ms) != 1)} " + (ms[0] if len(ms) == 1 else ", ".join(ms[:-1]) + " and " + ms[-1])
    held += ", and the stocks and flows that count them"
    if len(ms) == 1 and g.get("weak"):
        return held + "; only its collector ties it to the others there, so it is a subsystem of its own"
    if len(ms) == 1 and g.get("outside"):
        return held + "; a subsystem of its own: " + "; ".join(x["says"] for x in g["outside"][:2])
    if len(ms) == 1:
        return held + "; linked to no other materialization by a relation, a shared key or a collector"
    why = "; ".join(x["says"] for x in g["links"][:3])
    return f"{held}; together because {why}"


def _set(spec: Spec, ref: str, key: str, value: str) -> list[ye.Edit]:
    """``key: value`` set on a part where it is written (a map written on one line too, maps nested in it or not);
    nothing when it cannot be (a template's part, or written so it cannot be found)."""
    from .improve import ProposeError, _part
    from .improve import _set as set_
    try:
        return set_(spec, {"part": ref, "set": {key: value}})
    except (ProposeError, ye.EditError):
        pass
    try:
        _, path, at = _part(spec, ref)
    except (ProposeError, ye.EditError):
        return []
    old = ye.lines_of(path)[at - 1]
    m = re.match(r"^(\s*[^\s:]+\s*:\s*\{)(.*)$", old)
    if m is None:
        return []
    head, rest = m.group(1), m.group(2)
    top = rest.split("{", 1)[0]                     # its own keys, before any map nested in it
    had = re.search(rf"(^|,)(\s*){re.escape(key)}\s*:\s*[^,{{}}]*", top)
    if had:                                         # (a folded system's part: its system: written over)
        new = top[:had.start()] + f"{had.group(1)}{had.group(2)}{key}: {value}" + top[had.end():] + rest[len(top):]
        return [ye.Edit(str(path), [ye.Hunk(at, [old], [f"{head}{new}"])])] if new != rest else []
    return [ye.Edit(str(path), [ye.Hunk(at, [old], [f"{head}{key}: {value}, {rest.lstrip()}"])])]


def _entry_key(spec: Spec, system: str, key: str, value: str) -> list[ye.Edit]:
    """``key: value`` set on an existing ``systems:`` entry."""
    at = _system_line(spec, system)
    if at is None:
        return []
    ls = ye.lines_of(at[0])
    if re.search(r":\s*\{", ls[at[1] - 1]):
        return [ye.set_inline(at[0], at[1], key, value)]
    return [ye.set_key(at[0], at[1], key, value)]


def change(p, spec: Spec, g: dict, system: str, reused: str | None, why: str, requests: dict[str, dict]) -> dict:
    """One change (``improve.submit``'s form, with ``grouping``: what it rests on) for a group: a leaf system (or the
    one it joins), or a parent and its subsystems (``within:`` it). Each system's entry, each materialization's ``system:``
    (its leaf), and the parts about them at the top level (or in a member's own chain system, folded in) moved with
    them."""
    from .chaindraft import _file, _section_edits
    from .requests import evidence_of
    edits: list[ye.Edit] = []
    entries: list[list[str]] = []
    path = _file(spec, spec.items[g["hub"]])
    leaves = g.get("leaves") or []
    if leaves:
        desc = describe(spec, g, system)
        entries.append([f"  {system}:", f"    description: {desc}"])
        plan = [(lf["system"], lf, lf.get("reused"), system) for lf in leaves]
    else:
        desc = describe(spec, g, system)
        plan = [(system, g, reused, g.get("within"))]
    systems, moved, folded = [], [], []
    for name, lf, again, within in plan:
        d = describe(spec, lf, name) if leaves else desc
        if name not in spec.systems:
            entries.append([f"  {name}:", f"    description: {d}"] + ([f"    within: {within}"] if within else []))
        elif not lf.get("joins"):
            if again and len(lf["members"]) > 1:
                edits += _entry_key(spec, name, "description", ye.scalar(d))
            if within:
                edits += _entry_key(spec, name, "within", within)
        systems.append({"name": name, "within": within, "materializations": lf["members"], "new": name not in spec.systems,
                        "reused": again, "named": lf.get("named") or why, "description": d})
        for k in lf["new"]:
            e = _set(spec, f"items.{k}", "system", name)
            if not e:
                raise NoGrouping(f"materialization {k}: its system cannot be written where it is defined")
            edits += e
            moved.append(f"items.{k}")
        for k in lf["members"]:
            own = chain_system(spec, k)
            fold = own if own and own != name else None
            parts = chain_parts(spec, k)
            for kind, t in TABLES:
                for n in parts[t]:
                    x = getattr(spec, t)[n]
                    home = getattr(x, "system", None)
                    if template_made(getattr(x, "where", None)) or not (home is None or home == fold):
                        continue
                    ref = f"{kind}.{n}"
                    if ref in moved:
                        continue
                    e = _set(spec, ref, "system", name)
                    if e:
                        edits += e
                        moved.append(ref)
            if fold and fold not in folded:
                folded.append(fold)
                at = _system_line(spec, fold)
                if at is not None:
                    edits.append(ye.remove_entry(at[0], at[1]))
    if entries:
        edits = _section_edits(path, {"systems": entries}) + edits
    by: dict[str, list[ye.Edit]] = {}
    for e in edits:
        by.setdefault(e.file, []).append(e)
    files = [ye.coalesced(ye.merge(xs)).as_dict() for xs in by.values()]   # (a key put on one system's entry where
    #                                                                           a folded one's is taken away: one hunk)
    home = {k: s["name"] for s in systems for k in s["materializations"]}
    reasons = []
    for k in g["new"]:
        r = requests.get(k)
        mine_ = [x["says"] for x in g["links"] if k in (x["a"], x["b"])]
        says = (f"materialization {k} is defined at the top level; it belongs in system {home[k]}"
                + (f", within {system}" if leaves else "")
                + (": " + "; ".join(mine_)[:400] if mine_ else ": nothing links it to another materialization, so it is a system of its own"))
        reasons.append({"says": says, **({"evidence": evidence_of(r)} if r else {})})
    others = [ref for ref in moved if not ref.startswith("items.")]
    title = (f"System {system}" + (f" ({', '.join(s['name'] for s in systems)} within it)" if leaves else "")
             + ": " + ", ".join(g["members"])
             + (f", and {len(others)} part{'s' * (len(others) != 1)} about them" if others else ""))
    return {"kind": "structure", "title": title[:200], "parts": moved, "edit": {"files": files}, "confidence": 0.8,
            "reasons": reasons,
            "grouping": {"system": system, "new": system not in spec.systems, "reused": reused, "named": why,
                         "description": desc, "materializations": g["members"], "moved": g["new"], "parts": others,
                         "folded": folded, "links": g["links"], "weak": bool(g.get("weak")), "by": g.get("by", "rule"),
                         "systems": ([{"name": system, "within": None, "materializations": g["members"], "new": True,
                                       "parent": True, "named": why, "description": desc}] if leaves else []) + systems}}


def rule(p, spec: Spec, reqs: list[dict], ai: bool = False, most: int = 8) -> tuple[list[tuple[dict, dict]], list[tuple[dict, str]]]:
    """The rule tier on the ``materialization-top-level`` requests: each group whose materializations' requests are all among
    them (open, cited by no change) a change, at most ``most``; the rest ``(request, why)``: weak (the AI tier's), or
    waiting for a change of their group."""
    by = {str(r["about"]).removeprefix("materializations."): r for r in reqs}
    got = group(p, spec, ai)
    made, none, taken = [], [], _taken(spec)
    for k in got["weak"]:
        if k in by:
            s = ", ".join(sources(spec.items[k]))
            none.append(({**by[k], "weak": True}, f"materialization {k} is tied to the others of its collector ({s}) by the "
                                                  f"collector alone, and they are more than one system holds: which "
                                                  f"subsystem it belongs in is a guess nothing recorded settles"))
    for g in got["groups"]:
        if not all(k in by for k in g["new"]):
            for k in g["new"]:
                if k in by:
                    none.append(({**by[k], "wait": True},
                                 f"its group ({', '.join(g['members'])}) waits for a change of the others"))
            continue
        if len(made) >= most:
            break
        system, reused, why = name_of(spec, g, taken)
        try:
            raw = change(p, spec, g, system, reused, why, by)
        except NoGrouping as e:
            for k in g["new"]:
                none.append((by[k], str(e)))
            continue
        made.append((by[g["new"][0]], raw))
    return made, none


# ---- the AI tier: the same evidence, its grouping held to the same checks

def brief(p, spec: Spec, names: list[str], known: dict | None = None) -> str:
    """What the AI tier is asked: the materializations to group (and those already in systems), each with its fields,
    states, sources and description, and the evidence between them; how to answer."""
    ks = mine(spec)
    every = links(p, spec, ks, known)
    lines = ["You group a model's materializations into systems, as a senior system dynamics modeller would. Each materialization",
             "fans out into 3 or 4 stocks, so a system holds one or two materializations (about 10 stocks at most); a part of",
             "the world with more is a parent system whose subsystems hold them (give each subsystem 'within': the",
             "parent's name; a parent holds no materialization itself). Name each in the model's own words (a plural noun or",
             "the part of the world: instances, kubernetes, workloads, paging; never 'group', 'feed' or 'misc'); a",
             "parent for what its subsystems share, a subsystem for its items. Evidence that materializations belong together,",
             "strongest first: a declared relation, a key field they share by value, the same collector. Every",
             "materialization named below under 'To place' goes in exactly one system: an existing one (by its name) or a",
             "new one. Never move a materialization already in a system.", "",
             "Answer only lines of JSON, one a system:",
             '{"system": {"name": "NAME", "description": "what it holds and why these belong together", '
             '"materializations": ["P", ...], "within": "PARENT or null"}}', "", "## To place", ""]
    for k in names:
        kd = spec.items[k]
        lines.append(json.dumps({"materialization": k, "description": kd.description or "", "states": kd.states,
                                 "fields": sorted(kd.declared or {}), "key": kd.key, "sources": sources(kd),
                                 "stocks": stocks_of(spec, k)}, ensure_ascii=False))
    there = [k for k in ks if spec.items[k].system]
    if there:
        lines += ["", "## Already in systems", ""]
        lines += [json.dumps({"materialization": k, "system": spec.items[k].system,
                              "description": spec.items[k].description or ""}, ensure_ascii=False) for k in there]
    if spec.systems:
        lines += ["", "## The systems the model has", ""]
        lines += [f"- {s}" + (f" (within {spec.within[s]})" if spec.within.get(s) else "") + f": {d or '(no description)'}"
                  for s, d in spec.systems.items()]
    near = [x for x in every if x["a"] in names or x["b"] in names]
    lines += ["", "## The evidence", ""] + ([f"- {x['how']}: {x['says']}" for x in near[:60]] or ["- none"])
    return "\n".join(lines)


def parse(text: str) -> list[dict]:
    """The systems an answer names: ``{name, description, materializations, within}``."""
    out = []
    for line in str(text or "").splitlines():
        line = line.strip().strip("`").strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        s = obj.get("system") if isinstance(obj, dict) else None
        if isinstance(s, dict) and isinstance(s.get("materializations"), list):
            out.append({"name": str(s.get("name") or "").strip(), "description": str(s.get("description") or "").strip(),
                        "materializations": [str(x) for x in s["materializations"]],
                        "within": str(s.get("within")).strip() if s.get("within") else None})
    return out


BAD_NAMES = ("group", "feed", "misc", "other", "others")


def checked(p, spec: Spec, answer: list[dict], names: list[str], reqs: dict[str, dict]) -> tuple[list[dict], list[str]]:
    """The AI tier's systems held to the rule's checks: each a valid free name (or an existing system), fitting a leaf
    (``fits``), each materialization one to place (never one already in a system), each placed once; a ``within:`` an
    existing system or a new parent's valid free name. Subsystems of one new parent are one change, as the rule's
    are. The changes made (``change``'s, ``by: ai``) and what was turned away, with why."""
    said, placed = [], set()
    taken = _taken(spec)
    every = links(p, spec, mine(spec))
    leaves = []
    for s in answer:
        name, ps, within = s["name"], [x for x in dict.fromkeys(s["materializations"])], s.get("within")
        moved = [x for x in ps if x in names and x not in placed]
        stay = [x for x in ps if x in spec.items and spec.items[x].system]
        bad = [x for x in ps if x not in names and x not in stay]
        if not NAME.match(name) or name in BAD_NAMES:
            said.append(f"{name or '(no name)'}: not a name in the model's words")
            continue
        if within is not None and (not NAME.match(within) or within in BAD_NAMES or within == name or
                                   (within not in spec.systems and within in taken)):
            said.append(f"{name}: within {within}: not an existing system nor a free name in the model's words")
            continue
        if bad:
            said.append(f"{name}: {', '.join(bad)} {'is' if len(bad) == 1 else 'are'} not among the materializations to place")
            continue
        if any(spec.items[x].system != name for x in stay):
            said.append(f"{name}: a materialization already in a system is never moved ({', '.join(stay)})")
            continue
        if not moved:
            said.append(f"{name}: no materialization to place")
            continue
        exists = name in spec.systems
        members = ([k for k in mine(spec) if spec.items[k].system == name] if exists else []) + moved
        if not fits(spec, members):
            said.append(f"{name}: {len(members)} materializations, about {sum(stocks_of(spec, k) for k in members)} stocks: "
                        f"more than a system holds ({LEAF} materializations, {LEAF_STOCKS} stocks); split it into subsystems "
                        f"within a parent")
            continue
        if not exists and name in taken:
            said.append(f"{name}: the name is taken (a materialization, a dashboard, a page or a system)")
            continue
        placed |= set(moved)
        taken.add(name)
        leaves.append({"members": members, "new": moved, "joins": name if exists else None, "hub": moved[0],
                       "weak": True, "by": "ai", "links": _inner(every, members), "system": name,
                       "reused": name if exists else None, "named": "named by the AI tier", "within": within,
                       "description": s["description"]})
    out = []
    parents: dict[str, list[dict]] = {}
    for lf in leaves:
        if lf["within"] and lf["within"] not in spec.systems:
            parents.setdefault(lf["within"], []).append(lf)
            continue
        try:
            raw = change(p, spec, lf, lf["system"], lf["reused"], lf["named"], reqs)
        except NoGrouping as e:
            said.append(f"{lf['system']}: {e}")
            continue
        out.append(_said(raw, lf))
    for parent, lfs in parents.items():
        ms = [m for lf in lfs for m in lf["members"]]
        g = {"members": ms, "new": [m for lf in lfs for m in lf["new"]], "joins": None, "hub": lfs[0]["hub"],
             "links": _inner(every, ms), "leaves": lfs, "weak": True, "by": "ai"}
        try:
            raw = change(p, spec, g, parent, None, "named by the AI tier", reqs)
        except NoGrouping as e:
            said.append(f"{parent}: {e}")
            continue
        for lf in lfs:
            raw = _said(raw, lf)
        out.append(raw)
    return out, said


def _said(raw: dict, lf: dict) -> dict:
    """The change with a new system's description as the AI tier wrote it."""
    if not lf.get("description") or lf.get("joins"):
        return raw
    raw = _described(raw, lf["system"], lf["description"])
    for s in raw["grouping"].get("systems") or []:
        if s["name"] == lf["system"]:
            s["description"] = lf["description"]
    if raw["grouping"]["system"] == lf["system"]:
        raw["grouping"]["description"] = lf["description"]
    return raw


def _described(raw: dict, name: str, text: str) -> dict:
    """The change with its new system's description as the AI tier wrote it."""
    for f in raw["edit"]["files"]:
        for h in f["hunks"]:
            for i, line in enumerate(h["new"]):
                if line.strip() == f"{name}:" and i + 1 < len(h["new"]) and h["new"][i + 1].strip().startswith("description:"):
                    pad = h["new"][i + 1][: len(h["new"][i + 1]) - len(h["new"][i + 1].lstrip())]
                    h["new"][i + 1] = f"{pad}description: {ye.scalar(text)}"
        f["diff"] = ye.Edit.from_dict({k: v for k, v in f.items() if k != "diff"}).diff()
    return raw


def ask(p, reqs: list[dict], model: str, timeout: float = 600.0, within=None) -> dict:
    """The AI tier on weak ``materialization-top-level`` requests: one call with the brief, its systems checked (``checked``).
    ``{"proposals", "cannot", "cost"}``, as ``modeller.answer`` says them."""
    import contextlib

    from . import modeller as md
    from .modeller_spend import Capped
    spec = p.model.spec
    names = [str(r["about"]).removeprefix("materializations.") for r in reqs]
    names = [k for k in names if k in spec.items and not spec.items[k].system]
    by = {str(r["about"]).removeprefix("materializations."): r for r in reqs}
    cost = {"usd": 0.0, "tokens_in": 0, "tokens_out": 0, "calls": 0, "seconds": 0.0, "model": model}
    if not names:
        return {"proposals": [], "cannot": [], "cost": cost}
    text = brief(p, spec, names)

    def capped(text, model, timeout):
        with (within(text) if within else contextlib.nullcontext([])) as box:
            box.append(got := md.call(text, model, timeout))
        return got
    try:
        got = md.asked(p, text, model, timeout, capped)
    except Capped as e:
        cost["capped"] = str(e)
        return {"proposals": [], "cannot": [], "cost": cost}
    cost["calls"] = 1
    for k in ("usd", "tokens_in", "tokens_out", "seconds"):
        cost[k] = round(cost[k] + got.get(k, 0), 6)
    if got.get("error"):
        cost["error"] = got["error"]
        return {"proposals": [], "cannot": [], "cost": cost}
    made, said = checked(p, spec, parse(got["result"]), names, by)
    placed = {k for raw in made for k in raw["grouping"]["moved"]}
    why = "; ".join(said)[:400] or "it placed it in no system"
    cannot = [{"cannot": by[k]["id"], "why": f"the AI tier's answer did not place it: {why}"} for k in names if k not in placed]
    return {"proposals": made, "cannot": cannot, "cost": cost}


# ---- judged

class _Edges:
    """The edges of *What a system contains* (scope.py), recorded rather than placed: each the things it joins."""

    def __init__(self, spec: Spec):
        from ..spec.scope import _Scope

        class Rec(_Scope):
            def __init__(self, spec):
                super().__init__(spec)
                self.all: list[tuple] = []

            def edge(self, nodes, why):
                nodes = [n for n in dict.fromkeys(nodes) if n is not None]
                if len(nodes) >= 2:
                    self.all.append(tuple(nodes))
        self.s = Rec(spec)
        self.s.edges()

    def held(self, spec: Spec, system: str) -> dict[str, int]:
        """The edges with every end in the system (at any depth: ``inside``) or some in it and some not (``crossing``);
        ergostat's own materializations are in none and left out."""
        out = {"inside": 0, "crossing": 0}
        for nodes in self.s.all:
            homes = [self.s.homes.get(n) for n in nodes]
            homes = [h for h in homes if h is not None]
            ins = [system in spec.chain(h) if h else False for h in homes]
            if len(ins) >= 2 and any(ins):
                out["inside" if all(ins) else "crossing"] += 1
        return out


def _dynamics(spec: Spec) -> dict:
    """What the replay reads of a model, part for part: never where a part is defined."""
    def eq(x):
        e = getattr(x, "equation", None)
        return None if e is None else str(getattr(e, "text", e))

    def sensors(x):
        return sorted(json.dumps({"items": s.items, "series": getattr(s, "series", None)}, sort_keys=True, default=str)
                      for s in x.sensors.values())
    return {"stocks": {n: sensors(x) for n, x in spec.stocks.items()},
            "flows": {n: [f.source, f.target, eq(f), sorted(map(str, f.driven_by)), sensors(f)] for n, f in spec.flows.items()},
            "auxiliaries": {n: [eq(a), sorted(map(str, a.driven_by)), sensors(a)] for n, a in spec.auxiliaries.items()},
            "parameters": {n: str(q.value) for n, q in spec.parameters.items()},
            "goals": {n: [str(g.of), str(getattr(g, "hold", ""))] for n, g in spec.goals.items()},
            "materializations": sorted(spec.items)}


def judged(p, x: dict, spec: Spec) -> tuple[str, str, dict]:
    """A grouping judged on what it is: it compiles, check finds nothing new, its dynamics are the model's part for
    part, and no system it makes or fills crosses more than it holds (``scorecard.systems`` over the parts, and the
    edges of *What a system contains* with the materializations). ``(verdict, why, evidence)``."""
    from . import scorecard as sc
    from . import trial as tr
    after = tr.spec_after(p, tr.edits_of(x))
    gr = x.get("grouping") or {}
    new = list((x.get("findings") or {}).get("new") or [])
    ev: dict = {"new_findings": new, "fit_before": (x.get("fit_before") or {}).get("total"),
                "fit_after": (x.get("fit_after") or {}).get("total")}
    if new:
        return "failed", f"check finds what it did not before: {', '.join(new[:4])}", ev
    if _dynamics(spec) != _dynamics(after):
        return "failed", "it changes what the replay reads (an equation, a flow, a sensor or a part), not only where parts are", ev
    edges = _Edges(after)
    systems = list(dict.fromkeys([*([gr["system"]] if gr.get("system") else []),          # at each level: the parent
                                  *(s["name"] for s in gr.get("systems") or [])]))     # and each subsystem
    held = {s: edges.held(after, s) for s in systems if s in after.systems or any(
        getattr(kd, "system", None) == s for kd in after.items.values())}
    parts = sc.systems(spec, after, {})
    ev.update({"systems": held, "parts": parts})
    worse = [s for s, v in held.items() if v["crossing"] > v["inside"]] + list((parts or {}).get("worse") or [])
    if worse:
        return "failed", ("crosses more than it holds: " + "; ".join(
            f"{s}: {held[s]['inside']} inside, {held[s]['crossing']} across" if s in held else f"{s} (its parts)"
            for s in dict.fromkeys(worse))), ev
    said = "; ".join(f"system {s} holds {v['inside']} link{'s' * (v['inside'] != 1)} and {v['crossing']} cross{'es' if v['crossing'] != 1 else 'es'}"
                     .replace("0 crosses", "nothing crosses") if v["inside"] or v["crossing"] else f"system {s}: no stock, flow or relation of the model links its parts yet, and nothing crosses it"
                     for s, v in held.items())
    return "passed", (f"it compiles, check finds nothing new, its dynamics are the model's part for part (the replay and "
                      f"the fit are the same), and {said or 'nothing crosses it'}"), ev


# ---- a materialization drafted: placed in a system

def place(p, spec: Spec, name: str, body: str) -> dict | None:
    """Where a newly drafted materialization goes (SPEC §12e): an existing system the evidence links it to (a relation it
    declares, a key field it shares by name with a materialization there, or the same collector), while that leaf has room
    for it (``fits``); a leaf that has none, within a parent: a new subsystem of that parent; else a new system of its
    own, named for its items. ``{system, new, within, why}``; None
    when the model has no other materialization of its own (one alone needs no system) or the body names its system."""
    import yaml
    try:
        data = yaml.safe_load(body) if body and body.strip() else {}
    except yaml.YAMLError:
        return None
    if not isinstance(data, dict) or data.get("system") or not mine(spec) or name in spec.items:
        return None
    rel: set[str] = set()
    for r in (data.get("relations") or {}).values() if isinstance(data.get("relations"), dict) else ():
        r = r.get("materialization") if isinstance(r, dict) else r       # a materialization, a list of them, or {materialization:}
        rel |= {str(q) for q in (r if isinstance(r, list) else [r]) if q}
    fields = {str(f) for f in (data.get("fields") or {}) if str(f) not in GENERIC}
    keys = {str(f) for f in (data.get("key") or [])} if isinstance(data.get("key"), list) else set()
    q = str(data.get("query") or "")
    srcs = set(re.findall(r"""\bsource\s*==\s*['"]([^'"]+)['"]""", q))
    best = None
    for k in mine(spec):
        kd = spec.items[k]
        s = kd.system
        if not s:
            continue
        there = [x for x in mine(spec) if spec.items[x].system == s]
        room = len(there) < LEAF and sum(stocks_of(spec, x) for x in there) <= LEAF_STOCKS
        if not room and not spec.within.get(s):
            continue
        shared = sorted((fields | keys) & set(kd.declared or {}) - GENERIC)
        ids = [f for f in shared if re.search(r"(^id$|_id$|-id$|arn$|_name$)", f) or f in (kd.key or [])]
        score, why = 0, ""
        if k in rel:
            score, why = 4, f"its relation names {k}'s items"
        elif ids:
            score, why = 3, f"it shares the key field {ids[0]} with {k}"
        elif srcs & set(sources(kd)):
            score, why = 1, f"it reads the same collector as {k} ({sorted(srcs & set(sources(kd)))[0]})"
        if score and (best is None or score > best[0]):
            best = (score, s, why, room)
    from .chaindraft import _free, items_word
    if best is not None and best[3]:
        return {"system": best[1], "new": False, "within": None, "why": f"{best[2]}, in system {best[1]}"}
    w = _free(items_word(name), _taken(spec))
    if best is not None:
        parent = spec.within[best[1]]
        return {"system": w, "new": True, "within": parent,
                "why": f"{best[2]}, whose system {best[1]} is full: a subsystem of its own within {parent}"}
    return {"system": w, "new": True, "within": None,
            "why": "nothing links it to a materialization in a system: a system of its own, named for its items"}
