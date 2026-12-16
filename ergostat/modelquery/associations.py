"""The ``associations`` step (story 9, docs/stories/09-how-do-my-kinds-of-things-relate.md; docs/proposals/associations.md):
the materializations a select step leaves as entities, and the associations between them, a row each, with their role in
words, their cardinality and the multiplicity at each end, their source, whether they were declared or inferred and
how many links they hold now. ``as graph`` draws it as an entity-relationship diagram (S5: a node a materialization, an edge
an association), ``as table`` as rows.

Read from the model (each materialization's ``relations:``, with ``role:``, ``cardinality:``, ``from:`` and ``inferred:``)
and the item index's kept counts (the SQL view ``association_counts``: one read for every association, never a count
over its links), and each materialization's items (``item_list``, one count a materialization). Never the event record."""

from __future__ import annotations

from urllib.parse import quote

from .rows import COMPILED, COMPUTED, LITERAL, READINGS, Rows, col

COLUMNS = ("from", "role", "to", "inverse", "cardinality", "from end", "to end", "source", "declared", "links",
           "from linked", "to linked", "most", "relation", "system", "link")
NODE_FIELDS = ("objects", "open")       # a node's numbers; its words: name, key, system, states, says


def _words(name: str) -> str:
    return name.replace("_", " ")


def _end(lo_zero: bool, many: bool | None) -> str:
    """A multiplicity in UML's words: ``1``, ``0..1``, ``1..*``, ``0..*`` (``many`` None: not known, many)."""
    if many is None or many:
        return "0..*" if lo_zero else "1..*"
    return "0..1" if lo_zero else "1"


def _cardinality(left_many: bool, right_many: bool) -> str:
    return f"{'N' if left_many else '1'}:{('M' if left_many else 'N') if right_many else '1'}"


def source_words(k: str, r) -> str:
    """Where an association's links come from: a field, events naming both, or causation."""
    if r.source == "caused":
        return "caused"
    if r.source:
        return f"event {r.source}"
    return f"field {k}.{r.name}"


def _objects(a, name: str) -> int | None:
    from .rows import _one_number
    got = _one_number(a, "select count(*) from item_list where materialization = :materialization", {"materialization": name})
    return None if got is None else int(got)


def _counts(a) -> dict[tuple[str, str], dict]:
    got = a.sql("select materialization, relation, links, from_linked, to_linked, from_most, to_most "
                "from association_counts", {})
    out = {}
    for p, r, links, fl, tl, fm, tm in (got[1] if got else []):
        out[(str(p), str(r))] = {"links": int(links or 0), "from linked": int(fl or 0), "to linked": int(tl or 0),
                                 "from most": int(fm or 0), "to most": int(tm or 0)}
    return out


def associations(a, g, parts: set[str], at) -> Rows:
    """A row an association with either end among the materializations ``parts`` hold (its far end a stub when outside),
    each once, declared from the materialization whose ``relations:`` names it."""
    cols = [col("from", role="link", cls=LITERAL), col("role", role="dim", cls=LITERAL), col("to", role="link", cls=LITERAL),
            col("inverse", cls=LITERAL), col("cardinality", role="dim", cls=COMPUTED), col("from end", cls=COMPUTED),
            col("to end", cls=COMPUTED), col("source", cls=LITERAL), col("declared", role="dim", cls=LITERAL),
            col("links", "number", "measure"), col("from linked", "number", "measure"),
            col("to linked", "number", "measure"), col("most", cls=COMPILED), col("relation", cls=LITERAL),
            col("system", role="dim", cls=LITERAL), col("link", cls=COMPUTED)]
    kept = sorted({g.nodes[i].name for i in parts if g.nodes[i].kind == "materialization"})
    items = getattr(a.spec, "items", None) or {} if a.spec is not None else {}
    if not kept:
        return Rows("associations", cols, [])
    found = []
    for name, k in sorted(items.items()):
        for r in (getattr(k, "relations", None) or {}).values():
            for t in r.kinds:
                if (name in kept or t in kept) and not (name.startswith("ergostat.") and name not in kept) \
                        and not (t.startswith("ergostat.") and t not in kept):
                    found.append((name, r, t))
    if not found:
        return Rows("associations", cols, [], of=kept)
    a.computed_reading("associations", "links")
    counts = _counts(a)
    objects: dict[str, int | None] = {}

    def objs(p: str) -> int | None:
        if p not in objects:
            objects[p] = _objects(a, p)
        return objects[p]
    rows = []
    for name, r, t in found:
        c = counts.get((name, r.name))
        links = c["links"] if c else 0
        n_from, n_to = objs(name), objs(t)
        if c and links:
            from_many, to_many = c["to most"] > 1, c["from most"] > 1
            counted = _cardinality(from_many, to_many)
            from_zero = n_to is not None and c["to linked"] < n_to      # (a target no item of the other links)
            to_zero = n_from is not None and c["from linked"] < n_from
        else:
            from_many = to_many = None
            counted = None
            from_zero = to_zero = True
        card = r.cardinality or counted
        if r.cardinality and not (c and links):          # (written, nothing counted yet: its letters say how many)
            left, right = r.cardinality.split(":")
            from_many, to_many = left != "1", right != "1"
        node = g.nodes.get(f"materialization.{name}")
        rows.append({"from": name, "role": _words(r.role or r.name), "to": t, "inverse": _words(r.inverse),
                     "cardinality": card, "from end": _end(from_zero, from_many), "to end": _end(to_zero, to_many),
                     "source": source_words(name, r), "declared": "inferred" if r.inferred else "declared",
                     "links": links, "from linked": c["from linked"] if c else 0, "to linked": c["to linked"] if c else 0,
                     "most": f"{c['from most']} · {c['to most']}" if c and links else None, "relation": r.name,
                     "system": (node.system if node is not None else None) or "",
                     "link": f"/items/{quote(name, safe='')}?var-with={quote(r.name, safe='')}"})
    return Rows("associations", cols, rows, of=kept)


def _scope(start: str | None, system: str) -> tuple[str, str | None]:
    """Where a materialization of ``system`` is drawn from ``start``: its group (the subsystem one level in, "" the start's
    own), and the deeper subsystem it is folded into (None: drawn as itself)."""
    base = [] if not start or start == "all" else start.split("/")
    parts = [x for x in (system or "").split("/") if x]
    rest = parts[len(base):] if parts[:len(base)] == base else parts
    if not rest:
        return "", None
    group = "/".join([*base, rest[0]]) if base else rest[0]
    if len(rest) == 1:
        return group, None
    return group, "/".join([*base, *rest[:2]]) if base else "/".join(rest[:2])


def graph(a, g, rows: Rows, start: str | None) -> dict:
    """The S5 graph of the associations' rows: a node a materialization (its name, how many items and how many open, its
    key, its system, its states: "" for one with none), an edge an association with its columns as fields (words as
    text); a subsystem one level in grouped, a deeper one folded into one node ("N kinds of thing").

    The entity-relationship diagram (C6 ``node.datasheet``, 2026-12-16): each kind's node carries its datasheet
    (``nodes.sheets``: its fields, each said in a few words, those that are relations left out: they are its edges);
    each edge runs from what a relation names to the kind naming it (a question before the hypotheses answering it: the
    relation's declared direction, which ``precedence:`` says of its items too), so the layers follow the relations,
    and carries its fan-out (``fan``: parents linked → children; ``each``: the median a parent and the range); the
    nodes are given in the order their writers first wrote (a tie-break of input order, never a pinned place)."""
    from ..datasources._frames import _graph
    from ..query.graphs import panel
    items = getattr(a.spec, "items", None) or {} if a.spec is not None else {}
    names = list(dict.fromkeys([*rows.of, *(x for r in rows.rows for x in (r["from"], r["to"]))]))
    first = _first_written(a, names)
    given = {p: j for j, p in enumerate(names)}
    names.sort(key=lambda p: (first.get(p, float("inf")), given[p]))
    folded: dict[str, list[str]] = {}
    where: dict[str, str] = {}                         # a materialization → its node's id
    group: dict[str, str] = {}
    for p in names:
        n = g.nodes.get(f"materialization.{p}")
        grp, fold = _scope(start, (n.system if n is not None else None) or "")
        if fold is not None:
            folded.setdefault(fold, []).append(p)
            where[p] = f"system.{fold}"
            group[f"system.{fold}"] = grp
        else:
            where[p] = f"materialization.{p}"
            group[f"materialization.{p}"] = grp
    ids = list(dict.fromkeys(where[p] for p in names))
    read = READINGS["materialization"]
    nums = {f: [] for f in NODE_FIELDS}
    words = {f: [] for f in ("name", "key", "system", "states", "says", "link")}
    sheets: list[dict | None] = []
    for i in ids:
        if i.startswith("system."):
            sysname, ps = i[len("system."):], folded[i[len("system."):]]
            for f in NODE_FIELDS:
                nums[f].append(None)
            words["name"].append(sysname.rsplit("/", 1)[-1])
            words["key"].append("")
            words["system"].append(sysname)
            words["states"].append("")
            words["says"].append(f"{len(ps)} kind{'' if len(ps) == 1 else 's'} of thing")
            words["link"].append(f"/{quote(sysname)}/diagrams")
            sheets.append(None)
            continue
        p = i[len("materialization."):]
        node = g.nodes.get(i)
        k = items.get(p)
        for f in NODE_FIELDS:
            v = a.reading(i, f, read[f][2], a, node) if node is not None and f in read else None
            nums[f].append(None if v is None else float(v))
        states = [s for s in (getattr(k, "states", None) or []) if s not in ("leased", "dead")]
        key = getattr(k, "key", None)
        words["name"].append(p)
        words["key"].append(", ".join(map(str, key)) if key else "id")
        words["system"].append((node.system if node is not None else None) or "")
        words["states"].append(", ".join(states))
        o, op = nums["objects"][-1], nums["open"][-1]
        many = "item" if o == 1 else "items"
        words["says"].append(f"{fmt(o)} {many}, " + ("no states" if not states else f"{fmt(op)} open")
                             if o is not None else ("no states" if not states else ""))
        words["link"].append(f"/items/{quote(p, safe='')}")
        sheets.append(node_sheet(a, p, o))
    es = rows.rows
    for r in es:
        r.update(fan_out(a, r))
        rel = (getattr(items.get(r["from"]), "relations", None) or {}).get(r["relation"])
        left, _, right = str(r.get("cardinality") or "").partition(":")
        # (what the relation names first: precedence: says so; a many-to-one names its one, a one-to-many is it; a
        #  one-to-one orders nothing, drawn the way it is declared)
        named_first = bool(getattr(rel, "precedence", False)) or (left not in ("", "1") and right == "1")
        orders = named_first or (left == "1" and right not in ("", "1"))
        r["flip"] = named_first
        r["orders"] = "yes" if orders else ""
        r["says"] = f"{r['role']} {'◂' if named_first else '▸'}"
        r["source end"], r["target end"] = (r["to end"], r["from end"]) if named_first else (r["from end"], r["to end"])
    eids = [f"{r['from']}.{r['relation']}->{r['to']}" for r in es]
    text = lambda name: {"name": name, "type": "text", "values": [r.get(name) for r in es]}    # noqa: E731
    full = {"kind": "model",
            "nodes": {"id": ids, "label": words["name"], "type": ["system" if i.startswith("system.") else "materialization"
                                                                  for i in ids],
                      "group": [group[i] for i in ids],
                      "fields": [*({"name": f, "values": nums[f]} for f in NODE_FIELDS),
                                 *({"name": f, "type": "text", "values": words[f]} for f in words)]},
            # (each edge from what its relation names to the kind naming it: the named first, as the relation says)
            "edges": {"id": eids, "source": [where[r["to"] if r["flip"] else r["from"]] for r in es],
                      "target": [where[r["from"] if r["flip"] else r["to"]] for r in es],
                      "relation": [r["role"] or r["relation"] for r in es],
                      "evidence": ["inferred" if r["declared"] == "inferred" else "declared" for r in es],
                      "n": [r["links"] for r in es],
                      "confidence": [None for _ in es],
                      "fields": [{"name": "links", "values": [r["links"] for r in es]},
                                 *(text(c) for c in ("role", "inverse", "cardinality", "from end", "to end", "source",
                                                     "declared", "most", "relation", "link", "from", "to", "fan",
                                                     "each", "says", "orders", "source end", "target end"))]},
            "semantics": {"paths_real": False}, "time": {"mode": "snapshot"},
            "omitted": {"nodes": 0, "edges": 0, "weight_share": 0, "how": ""}}
    out = panel(_graph(full), {})
    if any(sheets) and isinstance(out.get("nodes"), dict):
        by = dict(zip(ids, sheets, strict=True))      # (the answer's nodes in its own order: each its datasheet)
        out["nodes"]["sheets"] = [by.get(x) for x in out["nodes"].get("id", [])]
    kinds = sum(1 for i in ids if i.startswith("materialization.")) + sum(len(v) for v in folded.values())
    inferred = sum(1 for r in es if r["declared"] == "inferred")
    out["said"] = [*out.get("said", []), f"{kinds} kind{'' if kinds == 1 else 's'} of thing, {len(es)} "
                   f"association{'' if len(es) == 1 else 's'}" + (f", {inferred} inferred" if inferred else "")
                   + ("; each edge: the parents linked → their children, and the median a parent (its range)"
                      if any(r.get("fan") for r in es) else "")]
    out["draw"] = DRAWN                               # (how it is drawn unless the panel says: its options' defaults)
    return out


MOST_BOX_FIELDS = 60      # a box's fields sent, at most (the first SHOWN_BOX_FIELDS drawn, the rest opened in place)
SHOWN_BOX_FIELDS = 6


def node_sheet(a, p: str, objects) -> dict | None:
    """A kind's datasheet as its box draws it: what it is (its description), how many items and its key, then its
    fields (the key first, then its state, then those it shows, then the rest it declares, then those its items hold
    that it does not declare: inferred), each said in a few words (datasheet.field_said), never a relation's field (an
    edge) or a lease."""
    from . import rows as R
    from .datasheet import field_said
    try:
        sc = a.reading(f"materialization.{p}", "schema", R.schema, a, p)
    except Exception:                                  # (a kind the index cannot say: its box its words alone)
        return None
    kind = (getattr(a.spec, "items", None) or {}).get(p)
    rels = set(getattr(kind, "relations", None) or {}) | set(R.relation_targets(a.spec, p))
    key = [str(x) for x in (sc.get("key") or [])]
    shown = [str(x) for x in (getattr(kind, "show", None) or ())]
    declared = [str(x) for x in (getattr(kind, "declared", None) or {})]
    fs = {f["name"]: f for f in sc.get("fields") or [] if f["name"] not in rels and f["name"] != "lease"}
    rank = {n: i for i, n in reversed(list(enumerate([*key, "state", *shown, *declared])))}   # (each at its first place)
    order = sorted(fs, key=lambda n: (rank.get(n, len(rank)), n))
    n_items = sc.get("items")
    out = []
    for n in order[:MOST_BOX_FIELDS]:
        f = fs[n]
        said = field_said(f, n_items)
        out.append({"name": n, "word": said["type word"], "held": said["held"], "fill": said["fill"],
                    "inferred": said["inferred"], "description": f.get("description")})
    facts = [x for x in (f"{fmt(n_items if n_items is not None else objects)} items" if (n_items if n_items is not None
                                                                                          else objects) is not None
                         else None, f"key {', '.join(key)}" if key else None) if x]
    return {"description": sc.get("description"), "facts": facts, "fields": out, "count": len(order),
            "shown": SHOWN_BOX_FIELDS, "relations": sorted(rels & set(sc_names(sc)))}


def sc_names(sc: dict) -> list[str]:
    return [f["name"] for f in sc.get("fields") or []]


def fan_out(a, r: dict) -> dict:
    """An association's fan-out, from its links in the item index (one grouped query, a row a parent: bounded by the
    objects held, never the record): the parent is what the relation names (a question its hypotheses name), or the
    item naming many (a 1:N relation); ``fan`` the parents linked (of all) → the children, ``each`` the median children a
    parent and their range, said as a median."""
    card = str(r.get("cardinality") or "")
    if not r.get("links"):
        return {"fan": None, "each": None}
    left, _, right = card.partition(":")
    by_source = left == "1" and right not in ("", "1")          # (1:N: the item naming many is the parent)
    col_ = "id" if by_source else "target"
    got = a.sql(f"select {col_}, count(distinct {'target' if by_source else 'id'}) from item_links "
                "where materialization = :materialization and relation = :relation group by 1",
                {"materialization": r["from"], "relation": r["relation"]})
    counts = sorted(int(c or 0) for _p, c in (got[1] if got else []))
    if not counts:
        return {"fan": None, "each": None}
    parents_all = _objects(a, r["from"] if by_source else r["to"])
    kids = a.sql(f"select count(distinct {'target' if by_source else 'id'}) from item_links "
                 "where materialization = :materialization and relation = :relation",
                 {"materialization": r["from"], "relation": r["relation"]})
    children = int(kids[1][0][0] or 0) if kids and kids[1] else sum(counts)
    linked = len(counts)
    lead = f"{fmt(linked)} of {fmt(parents_all)}" if parents_all and linked < parents_all else fmt(linked)
    med = counts[len(counts) // 2] if len(counts) % 2 else (counts[len(counts) // 2 - 1] + counts[len(counts) // 2]) / 2
    lo, hi = counts[0], counts[-1]
    if lo == hi:
        each = f"{fmt(lo)} : 1 each" if lo == 1 and card == "1:1" else f"{fmt(lo)} each"
    else:
        each = f"{fmt(med)} each ({fmt(lo)}–{fmt(hi)})"
    return {"fan": f"{lead} → {fmt(children)}", "each": each}


def _first_written(a, names: list[str]) -> dict[str, float]:
    """When each kind's first item arrived (the item index's earliest ``arrived``): the order its writers first wrote,
    given to the layout as input order (a tie-break within a layer), never a place."""
    if not names:
        return {}
    ps = {f"k{j}": n for j, n in enumerate(names)}
    got = a.sql("select materialization, min(arrived) from item_list where materialization in ("
                + ", ".join(f":{k}" for k in ps) + ") group by materialization", ps)
    return {str(p): float(t) for p, t in (got[1] if got else []) if t is not None}


# The ER diagram's drawing, carried by its answer as the defaults of C6's options (a panel's own `draw:` over them, as a
# document's answer carries its format): left to right, each kind a box of its datasheet (its fields, six of them, the
# rest opened in place), each association from what it names to the kind naming it, with its role, its fan-out and
# its ends' words, dashed when only inferred, linked to its links, grouped by system.
DRAWN = {"layout": "right", "counts": False, "node": {"lines": ["{says}", "key {key}"], "datasheet": {"of": "fields"}},
         "edge": {"text": ["{says}", ["{fan}", "{cardinality} · {source} · {links|number}"], ["{each}", ""]],
                  "ends": {"from": "source end", "to": "target end"}, "dashed": "declared", "link": "link",
                  "orders": "orders"},
         "group": "group"}


def fmt(v) -> str:
    if v is None:
        return ""
    v = float(v)
    return f"{int(v):,}" if v == int(v) else f"{v:,.1f}"


__all__ = ["COLUMNS", "associations", "graph", "source_words", "COMPUTED"]




# ---- one item's links, grouped by association (the item page's Related section: the proposal's section 6)

MOST_SHOWN = 10          # an association's linked items listed on an item's page; the rest counted, with a link to all
MOST_READ = 2000         # links of one item read at most
ITEM_COLUMNS = ("association", "role", "materialization", "way", "count", "cardinality", "source", "declared", "item",
                "said", "state", "facts", "more", "link")


def _facts_words(v) -> str | None:
    """A link's own facts in words (``predicted setosa``): its event's fields it keeps."""
    import json
    if not v:
        return None
    try:
        d = json.loads(v) if isinstance(v, str) else v
    except ValueError:
        return str(v)
    if not isinstance(d, dict) or not d:
        return None
    return ", ".join(f"{k.replace('_', ' ')} {x}" for k, x in d.items())


def _value(v) -> str:
    return fmt(v) if isinstance(v, int | float) and not isinstance(v, bool) else str(v)


def _said(a, ids: list[str]) -> dict[str, tuple[str | None, str | None, str | None]]:
    """Each item's materialization, state and what it is in a few words: its name, else its representative fields'
    values (node.representative), read for those ids alone."""
    from .node import describe, representative
    got = describe(a, ids)
    out: dict = {}
    want: dict[str, list[str]] = {}
    for i in ids:
        x = got.get(i) or {}
        out[i] = (x.get("materialization"), x.get("state"), x.get("name"))
        if not x.get("name") and x.get("materialization"):
            want.setdefault(x["materialization"], []).append(i)
    for k, mine in want.items():
        fields, _ = representative(a, k)
        fields = [f for f in fields if f not in ("id", k)][:2]
        if not fields:
            continue
        ps = {"materialization": k, **{f"s{j}": x for j, x in enumerate(mine)}, **{f"f{j}": f for j, f in enumerate(fields)}}
        rows = a.sql("select id, field, value from item_fields where materialization = :materialization and id in ("
                     + ", ".join(f":s{j}" for j in range(len(mine))) + ") and field in ("
                     + ", ".join(f":f{j}" for j in range(len(fields))) + ")", ps)
        by: dict[str, dict] = {}
        for i, f, v in (rows[1] if rows else []):
            by.setdefault(i, {})[f] = v
        for i in mine:
            parts = []
            for j, f in enumerate(fields):
                v = by.get(i, {}).get(f)
                if v not in (None, ""):
                    parts.append(_value(v) if j == 0 else f"{f.replace('_', ' ')} {_value(v)}")
            p, st, _ = out[i]
            out[i] = (p, st, ", ".join(parts) or None)
    return out


def _flipped(card: str) -> str:
    """A cardinality read from the other end (N:1 is 1:N)."""
    left, right = card.split(":")
    many_l, many_r = left != "1", right != "1"
    return _cardinality(many_r, many_l)


def item_associations(a, prev: Rows, at) -> Rows:
    """One item's links, a row a linked item, grouped by association (``association``: its role, the other kind, how
    many this item has, its cardinality and source, the group's heading): those its relations name (``way`` it
    names) and those naming it by another's (names it, the inverse's words); each item by its id, what it is in a few
    words (``said``) and its state, the link's own facts (``facts``); at most ``MOST_SHOWN`` an association, then a row
    saying how many more with ``link`` to them all (the Query page). Read from the item index's links (item_links, by
    the item and by the id it names) and the model, never the record."""
    from urllib.parse import quote as q

    from .node import _one
    cols = [col("association", role="dim", cls=COMPUTED), col("role", role="dim", cls=LITERAL),
            col("materialization", role="dim"), col("way", role="dim", cls=COMPUTED), col("count", "number", "measure"),
            col("cardinality", cls=COMPUTED), col("source", cls=LITERAL), col("declared", role="dim", cls=LITERAL),
            col("item", role="link"), col("said", cls=COMPUTED), col("state", role="dim"), col("facts", cls=COMPILED),
            col("more", cls=COMPUTED), col("link", cls=COMPUTED)]
    item = _one(a, prev, "associations", at)
    k = prev.materialization
    if item is None or not k:
        return Rows("associations", cols, [], materialization=k)
    items = (getattr(a.spec, "items", None) or {}) if a.spec is not None else {}
    a.computed_reading(f"item.{item}", "associations")
    out_ = a.sql(f"select relation, target, facts from item_links where materialization = :materialization and id = :item "
                 f"limit {MOST_READ}", {"materialization": k, "item": item})
    in_ = a.sql(f"select materialization, id, relation, facts from item_links where target = :item limit {MOST_READ}",
                {"item": item})
    groups: dict[tuple, dict] = {}
    rels = getattr(items.get(k), "relations", None) or {}
    for rel, target, facts in (out_[1] if out_ else []):
        r = rels.get(rel)
        if r is None or str(rel).startswith("@"):
            continue
        other = next((t for t in r.kinds if t in items), r.kinds[0] if r.kinds else "")
        g = groups.setdefault(("it names", k, rel), {"r": r, "decl": k, "other": other, "links": {}})
        g["links"][str(target)] = facts
    for p, src, rel, facts in (in_[1] if in_ else []):
        r = (getattr(items.get(p), "relations", None) or {}).get(rel)
        if r is None or str(rel).startswith("@") or (p == k and str(src) == item):
            continue
        g = groups.setdefault(("names it", p, rel), {"r": r, "decl": p, "other": p, "links": {}})
        g["links"][str(src)] = facts
    if not groups:
        return Rows("associations", cols, [], materialization=k, of=[item])

    def role_of(gk) -> str:
        r = groups[gk]["r"]
        return _words(r.role or r.name) if gk[0] == "it names" else _words(r.inverse)
    order = sorted(groups, key=lambda gk: (gk[0] != "it names", role_of(gk), gk[1]))
    shown = {gk: sorted(groups[gk]["links"].items())[:MOST_SHOWN] for gk in order}
    said = _said(a, list(dict.fromkeys(i for gk in order for i, _ in shown[gk])))
    rows = []
    for gk in order:
        g = groups[gk]
        r, way = g["r"], gk[0]
        role = role_of(gk)
        n = len(g["links"])
        card = r.cardinality or ""
        if card and way == "names it":
            card = _flipped(card)
        src = source_words(g["decl"], r)
        head = (f"{role} · {g['other']} · {fmt(n)} ({card + ', ' if card else ''}{src})"
                + (" · inferred" if r.inferred else ""))
        base = {"association": head, "role": role, "materialization": g["other"], "way": way, "count": n,
                "cardinality": card or None, "source": src, "declared": "inferred" if r.inferred else "declared"}
        for i, facts in shown[gk]:
            p, st, words = said.get(i, (None, None, None))
            rows.append({**base, "item": i, "said": words, "state": st if p is not None else "not recorded",
                         "facts": _facts_words(facts), "more": None, "link": None})
        if n > len(shown[gk]):
            follow = r.name if way == "it names" else r.inverse
            text = f"all | item {item if ' ' not in item else repr(item)} | items | follow {follow} | as table"
            rows.append({**base, "item": None, "said": f"{fmt(n - len(shown[gk]))} more", "state": None, "facts": None,
                         "more": f"all {fmt(n)} →", "link": "/query?source=model&q=" + q(text, safe="")})
    return Rows("associations", cols, rows, materialization=k, of=[item])
