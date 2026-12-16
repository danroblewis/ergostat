"""``as datasheet`` (C19, decided 2026-12-16; docs/bible/proposals/record-shape.md): one thing drawn by its attributes,
each laid out by its type and size. No shape of its own: a table (S2) whose rows are things and whose columns are their
attributes, each column carrying its facts (``type``, ``unit``, ``description``, ``declared``, ``length``, ``words``,
``items``, ``section``, ``about``, ``key``; a reading's ``field`` and ``stat``), and a head a row (``heads``: its kind's
word, its name, its link, its facts, and ``off``, said only when a goal is off).

The grain is the query's, never the slice's accident (slice-invariant-audit.md, rule 4):

- ``as datasheet``: one datasheet, of the slice's focus. An item (its fields; ``of readings``: its row's readings), a
  goal (its readings, its loop in order, its crossings, its definition as written), a materialization (its readings; ``of
  fields``: its schema, the rows of ``as schema``), any other part (its readings). Rows already expanded (one item's
  ``fields``, an aggregation's readings, one row of anything) are that one thing.
- ``as datasheet per item``: one a item, stacked, the first ``MOST_SHEETS``, each with every field it holds.

Every value comes from what the steps already answer (rows.own_fields, rows.part_rows, rows.schema, the goal's
readings, crossings and definition): this module chooses and arranges, it reads nothing new of the record."""

from __future__ import annotations

from . import rows as R
from .parse import QueryError, Step

MOST_SHEETS = 20           # datasheets per item drawn, the rest said
MOST_COLUMNS = 60          # a datasheet's attributes, at most (the rest said)
MOST_CROSSINGS = 40        # a goal's crossings listed, newest first

# the readings each kind's datasheet says, in order (its readings: rows.READINGS); a kind not here: every reading it has
SHEET_READINGS = {
    "goal": ("description", "keeps", "holds", "value", "how far", "off since", "stuck at", "who acts", "times off",
             "back in", "trend", "behaviour", "stock", "sensors", "last read", "measured by"),
    "materialization": ("description", "objects", "open", "not finished", "by state", "arrived", "finished",
                        "finished states", "median took", "key fields", "id pattern", "states", "kinds of event",
                        "events taken"),
    "block": ("what", "rung", "now", "roles", "serves", "runs in window", "failed in window", "took p50", "took p90",
              "cost in window", "last run", "machine", "shares its agent with"),
}
# a goal's readings said in its head's grid (the rest under them, then its loop, crossings and definition, sectioned)
GOAL_HEAD = ("keeps", "holds", "value", "how far", "times off", "back in", "trend")
OFF_STATES = ("stuck", "correcting")


def answer(st, args: dict, at) -> dict:
    of, per = args.get("of"), args.get("per")
    if per == "item":
        return _per_item(st, at)
    if st.rows is None:
        return _focus(st, of, at)
    rows = st.rows
    if rows.kind == "aggregate":
        return _readings(st, rows, at)
    if len(rows.rows) != 1:
        if not rows.rows:
            return _sheet([], [], [], kind=rows.kind, empty="nothing here yet: no row to draw")
        raise QueryError(f"as datasheet draws one thing; these are {len(rows.rows)} rows: narrow them to one (| where "
                         f"id = '…', | first 1), or draw one each (as datasheet per item)", at)
    row = rows.rows[0]
    head = _row_head(st, rows, row)
    names = [c["name"] for c in rows.columns if not (rows.kind != "fields" and c["name"] in ("id",))]
    return _sheet([c for c in rows.columns if c["name"] in names], [row], [head], kind=rows.kind)


# ---- the slice's focus: one thing
def _one(st) -> str | None:
    sel, g = st.sel, st.g
    if sel.focus is not None and sel.focus in sel.parts:
        return sel.focus
    goals = list(dict.fromkeys(sel.goals))
    if len(goals) == 1 and f"goal.{goals[0]}" in g.nodes:
        return f"goal.{goals[0]}"
    ks = list(dict.fromkeys(sel.materializations))
    if len(ks) == 1 and f"materialization.{ks[0]}" in g.nodes:
        return f"materialization.{ks[0]}"
    if len(sel.parts) == 1:
        return next(iter(sel.parts))
    return None


def _focus(st, of: str | None, at) -> dict:
    from .answer import _run, as_schema
    sel = st.sel
    if sel.item is not None:                        # (an item: its fields, or its row's readings)
        _run(st, [Step("items", at, {}), *([] if of == "readings" else [Step("fields", at, {})])])
        rows = st.rows
        if not rows.rows:
            return _sheet([], [], [], kind="item", empty="It holds nothing it says yet.")
        row = rows.rows[0]
        k = rows.materialization
        head = {"kind": k or "item", "name": sel.item, "link": R.item_at(sel.item, k) if k else None,
                "facts": _item_facts(st, k, sel.item)}
        cols = [c for c in rows.columns if c["name"] != "id"]
        # (one item's datasheet: `of` its kind, never "fields", which says a schema, a row a field)
        return _sheet(cols, [row], [head], kind="item" if rows.kind == "fields" else rows.kind)
    one = _one(st)
    if one is None:
        if not sel.parts:
            return _sheet([], [], [], kind="parts", empty="not in the model yet: nothing selected")
        raise QueryError(f"as datasheet draws one thing (an item, a goal, a part); these are {len(sel.parts)} parts: "
                         "name one (goal G, item I, materialization M), or draw one each (as datasheet per item)", at)
    kind, name = one.split(".", 1)
    if kind == "materialization" and of == "fields":    # (its fields: its schema, drawn as a datasheet of them)
        sel.materializations = [name]
        return as_schema(st, at)
    if kind == "goal":
        return _goal(st, name, at)
    return _part(st, one, at)


def _readings_of(st, kind: str) -> list[str]:
    have = R.READINGS.get(kind, {})
    want = SHEET_READINGS.get(kind)
    return [c for c in want if c in have] if want else list(have)[:MOST_COLUMNS]


def _part(st, pid: str, at) -> dict:
    n = st.g.nodes[pid]
    shown = _readings_of(st, n.kind)
    rows = R.part_rows(st.a, st.g, [pid], shown, {})
    row = rows.rows[0] if rows.rows else {}
    cols = [{**c, **SAID_AS.get(c["name"], {})} for c in rows.columns if c["name"] not in ("id",)]
    head = {"kind": n.kind, "name": n.name, "link": None, "facts": [n.system] if n.system else []}
    return _sheet(cols, [row], [head], kind="parts")


# how a reading is laid out beyond its value's shape: a goal's description its own words (the lede); how it is
# measured (a query) ergostat's bookkeeping, folded
SAID_AS = {"description": {"own": True}, "measured by": {"type": "code", "about": "process"}}


def _goal(st, name: str, at) -> dict:
    """A goal: its own words the lede, the word off (red) only when it is off with where its loop is stuck, its
    readings in a grid, then its loop in order (a list of rows: role, part, rung, now), its crossings newest first and
    its definition as written, each a section; its bookkeeping (kind, system) folded."""
    a, g = st.a, st.g
    gid = f"goal.{name}"
    shown = ["state", "off since", "stuck at", *_readings_of(st, "goal")]
    got = R.part_rows(a, g, [gid], list(dict.fromkeys(shown)), {})
    row = dict(got.rows[0]) if got.rows else {}
    cols = {c["name"]: c for c in got.columns}
    out_cols: list[dict] = []
    for c in _readings_of(st, "goal"):
        if c in cols:
            out_cols.append({**cols[c], "section": "", **SAID_AS.get(c, {})})
    # its loop, in order: its sensors, then its controllers, then what acts (its valves), each with its rung and now
    loop = _loop_rows(st, gid)
    if loop:
        row["loop"] = loop
        out_cols.append({**R.col("loop", "list", cls=R.COMPUTED), "section": "Its loop, in order",
                         "description": "the parts that keep it, in the order a reading passes through them"})
    cross = _crossings(st, name)
    if cross:
        row["crossings"] = cross
        out_cols.append({**R.col("crossings", "list", cls=R.COMPUTED), "section": "Crossings, newest first",
                         "items": len(cross)})
    d = _definition(st, name)
    if d:
        row["as written"] = d
        out_cols.append({**R.col("as written", "code", cls=R.LITERAL), "section": "As written"})
    for i, c in enumerate(out_cols):                 # (its sections in this order)
        s = c.get("section")
        labels = list(dict.fromkeys(x.get("section") for x in out_cols))
        c["section_at"] = [labels.index(s), i]
    state = row.get("state")
    off = None
    if state in OFF_STATES:
        since = row.get("off since")
        where = row.get("stuck at")
        off = "off" + (f" since {stamp(since)}" if isinstance(since, int | float) else "") \
            + (f", stuck: {where}" if where else "")
    # (when it is off and stuck, its head's red line says so: those two readings are not said again in the grid)
    out_cols = [c for c in out_cols if c["name"] not in ("off since", "stuck at")]
    head = {"kind": "goal", "name": name, "link": None, "state": state,
            "facts": [x for x in (f"keeps {row['keeps']}" if row.get("keeps") else None,
                                  f"counts {row['stock']}" if row.get("stock") else None) if x],
            **({"off": off, "off_since": row.get("off since"), "stuck": row.get("stuck at")} if off else {})}
    return _sheet(out_cols, [row], [head], kind="goal")


def _loop_rows(st, gid: str) -> list[dict]:
    """A goal's loop as rows, in order: each sensor (its reading now and when), each controller, each part that acts."""
    a, g = st.a, st.g
    from .select import goal_loop
    parts = {p for p in goal_loop(g, a.model, gid.split(".", 1)[1]) if p in g.nodes}
    sensors = sorted(p for p in parts if g.nodes[p].kind == "sensor")
    blocks = sorted(p for p in parts if g.nodes[p].kind == "block")
    out: list[dict] = []
    if sensors:
        got = R.part_rows(a, g, sensors, ["latest", "last read"], {})
        for r in got.rows:
            out.append({"role": "sensor", "part": g.nodes[r["id"]].name, "rung": "built-in",
                        "now": f"read {_num(r.get('latest'))}" if r.get("latest") is not None else "not read yet",
                        "at": stamp(r["last read"]) if isinstance(r.get("last read"), int | float) else r.get("last read")})
    if blocks:
        got = R.part_rows(a, g, blocks, ["roles", "rung", "now"], {})
        by_role = {"controller": [], "valve": []}
        for r in got.rows:
            roles = [str(x) for x in (r.get("roles") or [])]
            role = "controller" if any(x.startswith("controller") for x in roles) else "valve"
            by_role[role].append({"role": role, "part": g.nodes[r["id"]].name, "rung": r.get("rung"),
                                  "now": r.get("now"), "at": None})
        out += by_role["controller"] + by_role["valve"]
    for r in out:
        if r.get("at") is None:
            r.pop("at")
    return out


def _crossings(st, name: str) -> list[str]:
    from .answer import _run
    try:
        sub = _fork_state(st)
        sub.sel.focus = f"goal.{name}"
        _run(sub, [Step("crossings", (0, 0), {})])
    except QueryError:
        return []
    rows = sub.rows.rows if sub.rows is not None else []
    out = []
    for r in rows[:MOST_CROSSINGS]:
        t = r.get("time")
        out.append(f"{r.get('crossing')} {stamp(t) if isinstance(t, int | float) else ''}".strip())
    return out


def _definition(st, name: str) -> str | None:
    from .answer import _run
    try:
        sub = _fork_state(st)
        sub.sel.focus = f"goal.{name}"
        _run(sub, [Step("definition", (0, 0), {})])
    except QueryError:
        return None
    d = sub.rows.doc if sub.rows is not None else None
    return d.get("text") if isinstance(d, dict) else None


def _fork_state(st):
    """A copy of the state for a step of its own (the goal's crossings, its definition), the slice narrowed to the goal."""
    import copy
    sub = copy.copy(st)
    sub.sel = copy.copy(st.sel)
    sub.sel.parts = set(st.sel.parts)
    sub.rows = None
    sub.shown = None
    return sub


# ---- per item: one a item, stacked
def _per_item(st, at) -> dict:
    from .answer import _run
    if st.rows is None:
        _run(st, [Step("items", at, {}), Step("first", at, {"n": MOST_SHEETS}),
                  Step("as", at, {"shape": "table", "panel": "datasheet", "per": "item"})])   # (every field its own)
        total = (st.rows.doc or {}).get("total") if isinstance(st.rows.doc, dict) else None
    else:
        total = None
    rows = st.rows
    if rows.kind not in ("items", "fields"):
        raise QueryError(f"as datasheet per item draws items, one each; these are rows of {rows.kind}", at)
    shown = rows.rows[:MOST_SHEETS]
    k = rows.materialization
    heads = [{"kind": r.get("materialization") or k or "item", "name": str(r.get("id")),
              "link": R.item_at(str(r.get("id")), r.get("materialization") or k) if r.get("id") else None,
              "facts": [x for x in (r.get("state"),) if x]} for r in shown]
    cols = [dict(c) for c in rows.columns if c["name"] not in ("id", "materialization")]
    if k:                                            # (each field's facts across its kind: how it is laid out)
        _profiled(st, k, cols)
    n = total if isinstance(total, int) else len(rows.rows)
    out = _sheet(cols, shown, heads, kind="items")
    out["total"] = n
    if n > len(shown):
        out["said"] = [f"the first {len(shown)} of {n} items"]
    return out


def _profiled(st, k: str, cols: list[dict]) -> None:
    """Each column of ``k``'s items with what its arrangement reads (as rows.own_fields gives an item's fields): its
    text's typical length and words, a list's typical items, the key, the loop's bookkeeping, its description."""
    a = st.a
    kind = (getattr(a.spec, "items", None) or {}).get(k)
    profile, lists = R.text_profile(a, k), R.list_profile(a, k)
    keys = {str(x) for x in (getattr(kind, "key", None) or ())}
    process = R.process_fields(kind) if kind is not None else set()
    described = _field_descriptions(st, k)
    for c in cols:
        f = c["name"]
        if f in profile:
            c["length"], c["words"] = profile[f]
        if f in lists:
            c["items"] = lists[f]
        if f in keys:
            c["key"] = True
        if f in process:
            c["about"] = "process"
        if described.get(f):
            c["description"] = described[f]


# ---- an aggregation's readings: one datasheet, each measure with the field it measures
def _readings(st, rows: R.Rows, at) -> dict:
    """``count, mean uses | as datasheet``: one row of readings, each with its field and statistic (its unit and its
    field's description); grouped (``count by rating``), each measure a map from the group's value to its reading, so
    the datasheet draws the maps as one aligned table."""
    doc = rows.doc or {}
    groups = list(doc.get("groups") or [])
    k = rows.materialization or _only_materialization(st)
    described = _field_descriptions(st, k) if k else {}
    measures = [c for c in rows.columns if c["name"] not in groups and c["name"] != "time"]
    for c in measures:
        f = c.get("field")
        if f and described.get(f):
            c["description"] = described[f]
    if groups:
        if len(groups) != 1 or doc.get("time"):
            raise QueryError("as datasheet draws readings grouped by one field (count by rating); over time, as series", at)
        gname = groups[0]
        row = {c["name"]: {str(r.get(gname)): r.get(c["name"]) for r in rows.rows[:MOST_COLUMNS]} for c in measures}
        cols = [{**c, "type": "json", "by": gname} for c in measures]
        head = {"kind": "readings of", "name": k or rows.kind, "facts": [f"{_said_measures(measures)} by {gname}"]}
        return _sheet(cols, [row], [head], kind="readings")
    if len(rows.rows) != 1:
        raise QueryError(f"as datasheet draws one row of readings; these are {len(rows.rows)}", at)
    head = {"kind": "readings of", "name": k or rows.kind, "facts": []}
    return _sheet(measures, [rows.rows[0]], [head], kind="readings")


def _said_measures(cols: list[dict]) -> str:
    return ", ".join(c["name"] for c in cols)


def _only_materialization(st) -> str | None:
    ks = list(dict.fromkeys(st.sel.materializations))
    return ks[0] if len(ks) == 1 else None


def _field_descriptions(st, k: str) -> dict[str, str]:
    from ..datasources._itemviews import model_rows
    m = model_rows(st.a.spec)
    return {f: desc for p, f, _ty, _v, _fold, _unit, desc, *_ in m["model_fields"] if p == k and desc}


# ---- heads
def _item_facts(st, k: str | None, item: str) -> list[str]:
    """An item's head facts: its state and when it was first and last changed (the item index's row)."""
    got = st.a.sql("select state, arrived, entered from item_list where materialization = :materialization and id = :id",
                   {"materialization": k, "id": item}) if k else None
    r = got[1][0] if got and got[1] else None
    if not r:
        return []
    state, first, last = r
    return [x for x in (state, f"first {stamp(first)}" if first else None,
                        f"last changed {stamp(last)}" if last else None) if x]


def _row_head(st, rows: R.Rows, row: dict) -> dict:
    if rows.kind == "fields":
        k = rows.materialization
        i = st.sel.item
        return {"kind": k or "item", "name": i or "", "link": R.item_at(i, k) if i and k else None,
                "facts": _item_facts(st, k, i) if i else []}
    if rows.kind == "items":
        k = row.get("materialization") or rows.materialization
        return {"kind": k or "item", "name": str(row.get("id") or ""), "facts": [x for x in (row.get("state"),) if x]}
    return {"kind": str(row.get("kind") or rows.kind), "name": str(row.get("name") or row.get("id") or ""), "facts": []}


def _sheet(cols: list[dict], rows: list[dict], heads: list[dict], kind: str, empty: str | None = None) -> dict:
    cols = cols[:MOST_COLUMNS]
    names = [c["name"] for c in cols]
    return {"shape": "table", "profile": "datasheet", "columns": cols, "rows": [[r.get(n) for n in names] for r in rows],
            "total": len(rows), "of": kind, "heads": heads, **({"empty": empty} if empty else {})}


# ---- a field of a schema, said (a datasheet of a materialization's fields, and an ERD's boxes)
def field_said(f: dict, items: int | None) -> dict:
    """What a schema's field is and what its objects hold, in a few words: its type's word (``key``, ``6 states``,
    ``yes/no``, ``number``, ``list``, ``words``), its values (a range, the commonest with their counts, or "each once"),
    and how full it is (``192 of 794``) only where it is not full; ``inferred`` when the model does not declare it."""
    ty = str(f.get("type") or "")
    spread = f.get("spread") or {}
    rows = [(r[0], r[1] if len(r) > 1 else None) for r in (spread.get("rows") or []) if isinstance(r, (list, tuple)) and r]
    distinct, filled = f.get("distinct"), f.get("filled")
    listed = ty.startswith("list") or any(isinstance(v, str) and v.startswith("[") for v, _c in rows[:3])
    word = ("key" if f.get("key") else f"{distinct} state{'' if distinct == 1 else 's'}" if f.get("name") == "state" and distinct
            else "yes/no" if ty in ("boolean", "bool") or spread.get("kind") == "booleans"
            else f"{len(f['values'])} values" if f.get("values")
            else "list" if listed else TYPE_WORDS.get(ty, ty) or ("number" if spread.get("kind") == "buckets" else "text"))
    held = None
    if spread.get("kind") == "buckets":
        st_ = spread.get("stats") or {}
        lo, hi = st_.get("min"), st_.get("max")
        unit = f" {f['unit']}" if f.get("unit") and f["unit"] not in ("count",) else ""
        if ty not in ("time",) and lo is not None and hi is not None:
            held = (f"{_num(lo)}{unit}" if lo == hi else f"{_num(lo)} – {_num(hi)}{unit}")
    elif listed:                                     # (a list: the items of its commonest non-empty value)
        import json
        for v, _c in sorted(rows, key=lambda x: -(x[1] or 0)):
            try:
                xs = json.loads(v) if isinstance(v, str) else v
            except ValueError:
                continue
            if isinstance(xs, list) and xs:
                held = ", ".join(_word(x) for x in xs[:3]) + (", …" if len(xs) > 3 else "")
                break
    elif rows:
        if distinct and filled and distinct == filled and filled > 1:
            held = "each once"
        else:
            top = sorted(rows, key=lambda x: -(x[1] or 0))
            yes = {"true": "yes", "false": "no", "1": "yes", "0": "no"} if word == "yes/no" else {}
            shown = [f"{yes.get(str(v).lower(), _word(v))} {c}" for v, c in top[:3]]
            held = " · ".join(shown) + (" · …" if len(top) > 3 else "")
            if word == "yes/no" and len(top) == 1:
                held = f"all {yes.get(str(top[0][0]).lower(), _word(top[0][0]))}"
    fill = f"{filled} of {items}" if isinstance(filled, int) and isinstance(items, int) and items and filled < items \
        else None
    return {"type word": word, "held": held, "fill": fill, "inferred": not f.get("declared", True)}


def stamp(t: float) -> str:
    """A moment in a datasheet's words: its time of day, with its date when not today."""
    import time as _t
    now = _t.localtime()
    lt = _t.localtime(float(t))
    return _t.strftime("%H:%M:%S" if lt[:3] == now[:3] else "%d %b %H:%M", lt)


TYPE_WORDS = {"integer": "int", "boolean": "yes/no", "list of any": "list", "map": "map", "object": "map"}


def _num(v) -> str:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return str(v)
    if x == int(x) and abs(x) < 1e15:
        return f"{int(x):,}"
    return f"{x:,.3g}" if abs(x) < 1 else f"{x:,.1f}".rstrip("0").rstrip(".")


def _word(v) -> str:
    s = str(v)
    return s if len(s) <= 24 else s[:23] + "…"


def schema_sheet(got: dict, kind=None) -> dict:
    """A schema's answer as a datasheet draws it: each field's words (field_said) beside its row, its fields in the
    model's order (the key, the state, those it shows, the rest it declares, then those its items hold that it does
    not declare, by name), and the head (the materialization's word and name, how many items, its key)."""
    items = got.get("items")
    for f in got.get("fields") or []:
        f.update(field_said(f, items))
    key = [str(x) for x in (got.get("key") or [])]
    shown = [str(x) for x in (getattr(kind, "show", None) or ())]
    declared = [str(x) for x in (getattr(kind, "declared", None) or {})]
    rank = {n: i for i, n in reversed(list(enumerate([*key, "state", *shown, *declared])))}
    got["fields"] = sorted(got.get("fields") or [], key=lambda f: (rank.get(f["name"], len(rank)), f["name"]))
    key = got.get("key") or []
    facts = [x for x in (f"{items:,} items" if isinstance(items, int) else None,
                         f"key {', '.join(map(str, key))}" if key else None) if x]
    return {"kind": "materialization", "name": got.get("materialization"), "facts": facts,
            "link": None}
