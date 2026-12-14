"""How a sensor is said on the diagrams: what it reads and how often ("items: alert, fired, every 5 s",
"prometheus: sum(queue_depth), every 30 s", "Jira: FF tickets approved, every 5 min"), the collectors
that turn an outside system into the items a count reads, and where an inflow from outside comes from.
Worked out from the model, never written (SPEC §6)."""

from __future__ import annotations

from .spec.ir import Sensor, Spec


def every_words(sec: float | None) -> str:
    """``5 s``, ``5 min``, ``2 h``, ``1 d``: a period as a reader says it."""
    if not sec:
        return ""
    for size, word in ((86400, "d"), (3600, "h"), (60, "min")):
        if sec >= size:
            return f"{sec / size:.3g} {word}"
    return f"{sec:.3g} s"


def how_often(x: Sensor) -> str:
    """``every 5 s``; ``on cron 0 9 * * *``; ``read by hand``."""
    if x.manual:
        return "read by hand"
    if x.cron:
        return f"on cron {x.cron}"
    return f"every {every_words(x.every)}" if x.every else ""


def _command(run: str) -> str:
    """``python3 bin/watch.py alert`` as ``watch.py alert``: the program and its arguments, its interpreter
    and folders left out."""
    words = run.split()
    if words and words[0].split("/")[-1].startswith(("python", "node", "bash", "sh", "ruby", "perl", "uv")) and len(words) > 1:
        words = words[1:]
    if len(words) > 1 and words[0] == "-m":                 # a module run: ergostat's own library says its step and its name
        mod, rest = words[1], words[2:]
        if mod.startswith("ergostat."):
            sub = next((w for w in rest if not w.startswith("-")), "")
            name = rest[rest.index("--name") + 1] if "--name" in rest[:-1] else ""
            return " ".join(x for x in (sub, name) if x) or mod
        words = [mod.split(".")[-1], *rest]
    if words:
        words[0] = words[0].split("/")[-1]
    return " ".join(words)


def command(spec: Spec, x: Sensor) -> str:
    """The program a sensor reads by: its ``run:``, or its daemon's (SPEC §9.7)."""
    return x.run or (spec.daemons[x.daemon].run if x.daemon in spec.daemons else "")


def short(text: str, n: int = 32) -> str:
    """At most ``n`` characters, an ellipsis where it is cut (the whole of it is in the panel)."""
    return text if len(text) <= n else text[:n - 1] + "…"


def what(spec: Spec, x: Sensor) -> str:
    """What a sensor reads, without how often: ``materialization: alert, fired``; ``prometheus: <query>``; its
    description when it says it (``Jira: FF tickets approved``); else its command."""
    if x.items:
        q = x.items
        kind = q.get("kind") or ""
        st = q.get("state")
        if q.get("entering") or q.get("leaving"):
            moving = f"entering {q['entering']}" if q.get("entering") else f"leaving {q['leaving']}"
            which = f"{moving}, over {every_words(q.get('over') or 3600.0)}"
        else:
            which = ", ".join(st) if isinstance(st, list) else (st or "any state")
        if q.get("measure") == "oldest":
            which = f"the oldest {which}"
        where = q.get("where") or {}
        cond = "".join(f", {k} = {', '.join(map(str, v)) if isinstance(v, list) else v}" for k, v in where.items())
        return f"materialization: {kind}, {which}{cond}"
    if x.query:
        src = spec.sources.get(x.query.get("source") or "")
        head = src.type if src is not None and src.type not in ("command",) else (x.query.get("source") or "query")
        body = x.query.get("promql") or x.query.get("sql") or ", ".join(f"{k} {v}" for k, v in x.query.items() if k != "source")
        return f"{head}: {body}"
    if x.events:                                     # a field of raw events (SPEC §6)
        from .spec.rawevents import words
        q = x.events
        if x.of.kind == "flow":
            how = f"the sum of {q['sum']}" if q.get("sum") else "how many"
            return f"events: {words(q)}, {how}, over {every_words(q.get('over') or 3600.0)}"
        return f"events: {words(q)}, the newest {q['value']}"
    if x.changes:
        c = x.changes
        return f"changes of {c.get('stock') or x.of.name}: {c.get('what') or 'net'}, over {every_words(c.get('over') or 3600.0)}"
    if x.builtin:
        return f"ergostat: {x.builtin.removeprefix('ergostat.')}"
    if x.manual:
        return x.description or "a person's reading"
    if x.description and len(x.description) <= 60:
        return x.description
    return f"{'daemon' if x.daemon else 'run'}: {short(_command(command(spec, x)))}"   # (the whole command: in its panel)


def reads(spec: Spec, x: Sensor) -> str:
    """What a sensor reads and how often: ``materialization: alert, fired, every 5 s``."""
    from .library.runs import sandboxed
    w, h = what(spec, x), how_often(x)
    if x.manual:
        return w if w == "a person's reading" else f"{w}, read by hand"
    return (f"{w}, {h}" if h else w) + (", sandboxed" if sandboxed(x) else "")


def collectors(spec: Spec) -> dict[str, list[Sensor]]:
    """For each materialization, the sensors taken to collect it: a command or a query on a flow that brings
    a stock counted by that kind in from outside. It polls the outside system and records what it saw
    as events about items (SPEC §6), so the counts of that kind are only as fresh as it is."""
    out: dict[str, list[Sensor]] = {}
    for st in spec.stocks.values():
        kinds = {x.items.get("kind") for x in st.sensors.values() if x.items and x.items.get("kind")}
        if not kinds:
            continue
        for f in spec.flows.values():
            if f.target != st.name or f.source:
                continue
            for x in f.sensors.values():
                if x.commands or x.query:
                    for k in sorted(kinds):
                        if all(y is not x for y in out.get(k, [])):
                            out.setdefault(k, []).append(x)
    return out


def source_name(x: Sensor, spec: Spec) -> str | None:
    """The outside system a sensor reads, where the model says it: a query's source, or what its
    description names before a colon (``Jira: FF tickets approved``)."""
    if x.query and x.query.get("source"):
        return x.query["source"]
    head, sep, _ = (x.description or "").partition(":")
    if sep and head.strip() and len(head.split()) <= 3:
        return head.strip()
    return None


def comes_from(spec: Spec, flow: str) -> str | None:
    """Where an inflow from outside comes from, where the model knows it: the block outside the control
    system that drives it (an external block, the world), its agent, or the system its sensor reads."""
    f = spec.flows.get(flow)
    if f is None or f.source:
        return None
    commanded = {t.name for b in spec.blocks.values() for t in b.targets() if t.kind == "block"}
    for b in spec.blocks.values():
        world = not b.reads() and b.name not in commanded
        if any(t.kind == "flow" and t.name == flow for t in b.targets()) and (b.type == "external" or world):
            ag = spec.agents.get(b.agent) if b.agent else None
            return ag.name if ag is not None and b.type == "external" else b.name
    for x in f.sensors.values():
        n = source_name(x, spec)
        if n:
            return n
    return None


def _sql_count(q: dict) -> str:
    """The SQL over the item views (datasources/_itemviews.py) that a stock's ``{materialization: K, state: S, where:}``
    sensor amounts to: what its count asks of the ``sql`` source (its measure ``oldest`` or ``age``: the hours since
    the oldest one's ``entered`` or ``first``)."""
    from .query.sources import lit
    st = q.get("state")
    states = st if isinstance(st, list) else [st] if st else []
    conds = [f"l.materialization = {lit(q.get('kind') or '')}"]
    if states:
        conds.append(f"l.state in ({', '.join(lit(s) for s in states)})")
    joins = []
    for i, (k, v) in enumerate((q.get("where") or {}).items()):
        vals = v if isinstance(v, list) else [v]
        joins.append(f" join item_labels w{i} on w{i}.id = l.id and w{i}.materialization = l.materialization and w{i}.label = {lit(k)}")
        conds.append(f"w{i}.value in ({', '.join(lit(x) for x in vals)})")
    count = {"oldest": "(:until - min(l.entered)) / 3600.0", "age": "(:until - min(l.first)) / 3600.0"}.get(
        q.get("measure") or "", "count(*)")
    return f"select {count} from item_list l{''.join(joins)} where {' and '.join(conds)}"


def measured_from(spec: Spec, name: str) -> dict:
    """What a stock (or an auxiliary) is measured from (SPEC §6, *What a stock is measured from*):

    - ``materialization``: its sensor counts a materialization's items, so the materialization is its unit: the materialization, its states
      and filter, and the SQL over the item views the count amounts to (the generator's text);
    - ``outside``: read from outside the model, unmodelled: a program (``run:``), PromQL or another query, a builtin
      measure, a person, a daemon or a journal, with its command or query (``how``, ``text``);
    - ``none``: no sensor measures it.

    A stock that lists its items with ``items:`` while something else counts them (the unexplained events: a program
    counts, a materialization lists) says that materialization as ``items``, one click away."""
    st = spec.stocks.get(name) or spec.auxiliaries.get(name)
    if st is None:
        return {"from": "none", "says": "not in the model"}
    listed = getattr(st, "items", None) or None
    extra = {"items": {"materialization": listed.get("kind"), "state": listed.get("state") or []}} if listed else {}
    for x in st.sensors.values():
        if x.items and not (x.items.get("entering") or x.items.get("leaving")):
            q = x.items
            s = q.get("state")
            return {"from": "materialization", "sensor": x.name, "materialization": q.get("kind"),
                    "state": s if isinstance(s, list) else [s] if s else [], "where": q.get("where") or {},
                    "measure": q.get("measure") or "count", "sql": _sql_count(q), "says": what(spec, x),
                    "items": {"materialization": q.get("kind"), "state": s if isinstance(s, list) else [s] if s else []}}
    for x in st.sensors.values():
        if x.query:
            how, text = ("promql", x.query["promql"]) if x.query.get("promql") else ("query", what(spec, x))
        elif x.builtin:
            how, text = "builtin", x.builtin
        elif x.manual:
            how, text = "manual", x.description or "a person's reading"
        elif x.journal:
            how, text = "journal", x.journal
        elif x.daemon:
            how, text = "daemon", command(spec, x)
        elif x.run:
            how, text = "program", x.run
        else:
            continue
        return {"from": "outside", "sensor": x.name, "how": how, "text": text, "says": reads(spec, x), **extra}
    return {"from": "none", "says": "no sensor measures it", **extra}
