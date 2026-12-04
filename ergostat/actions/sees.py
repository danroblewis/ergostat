"""``sees:`` on an ``ai`` block (docs/proposals/supervisor.md §3): read tools ergostat's own MCP server serves the
session beside its valves, as ``mcp__actions__NAME``. They run in ergostat's process, outside the session's sandbox,
and only read: they are sensors, never valves (invariant 2). None records an event that changes an item, the model or
the world.

- ``query``: a model query (or SQL, PromQL, the events language), asked as the Query page asks it, bounded in rows and
  time by the engine (``query.drafter.run_query``);
- the read-only tools of ``ergostat mcp`` (``READ``), answered by its own code (``mcp.Server.call``) on the same project.

The tools that write (``answer``, ``message``, ``record_event``, ``read_sensor``, ``report_done``, ``add_use``,
``scaffold``, ``report_upstream``, ``library_update``) are never served here."""

from __future__ import annotations

import json

READ = ("explain", "check", "findings", "status", "measures", "coherence", "residuals", "fit", "trust", "items", "why",
        "held_up", "events", "events_query", "events_shape", "events_kinds", "projection_try", "projection_review",
        "try_change", "inbox", "messages", "templates", "where_drawn", "spec")
ALL = ("query", "model_file", "changes", *READ)
ROWS = 60                      # rows of a query's answer given to the session
CELL = 400                     # characters of one cell

QUERY = {"name": "query", "description": "Ask the model a question, as the Query page asks it, and read the answer: "
         "source 'model' (the default) takes a model query (`all | where kind = goal | as table`; `all | item $item | "
         "items | lineage` says, per field, the run or event that set it: 'set in'; `all | where kind = block and name "
         "= B | runs` a block's runs, each with what woke it and what it did); 'sql' a SQL query over the projections' "
         "tables; 'promql' a PromQL query; 'events' the events language. since: the window, like 1h (default 1h); "
         "params: the page's words ($item, $goal, $agent ...). Read only.",
         "inputSchema": {"type": "object", "properties": {
             "text": {"type": "string"}, "source": {"type": "string", "enum": ["model", "sql", "promql", "events"]},
             "since": {"type": "string"}, "params": {"type": "object"}}, "required": ["text"]}}


FILE = {"name": "model_file", "description": "The text of one of the model's own files as it is now (default: its main "
        "ergostat.yaml), to write a proposal's edit against: an edit's replace must match it exactly. Read only.",
        "inputSchema": {"type": "object", "properties": {"file": {"type": "string"}}}}
CHANGES = {"name": "changes", "description": "The model changes made lately, newest first: each one's id, title, who "
           "made it, its kind, its state (checked, testing, passed, accepted: written, failed, refused, superseded, "
           "reverted), why, and the judge's verdict. by: only one maker's (a block's name). Read only.",
           "inputSchema": {"type": "object", "properties": {"by": {"type": "string"}, "n": {"type": "integer"}}}}
MOST_FILE = 200_000            # characters of a file given


# ``drafts:`` on an ``ai`` block: drafting tools, served as its read tools are. A loop design is a drawing with a
# simulator (docs/proposals/designing-loops-step-by-step.md): its steps are recorded on the design's own object
# (``ergostat.loop-design/NAME``), each with the block's agent as its maker and its rung; nothing in the model, an item
# its loops act on or the world changes, and adopting a design (adding roles) stays the owner's (invariant 3): no adopt.
DRAFTS = {"loop-design": ("loop_design_new", "loop_design_list", "loop_design_show", "loop_design_next",
                          "loop_design_step", "loop_design_back", "loop_design_expand", "loop_design_play")}


def draft_names(raw) -> list[str]:
    """The tool names a block's ``drafts:`` gives."""
    got = [raw] if isinstance(raw, str) else list(raw or [])
    return [t for d in got for t in DRAFTS.get(d, ())]


def names(raw) -> list[str]:
    """What a block's ``sees:`` gives, in order: ``all`` is every read tool."""
    got = [raw] if isinstance(raw, str) else list(raw or [])
    return list(ALL) if "all" in got else [n for n in ALL if n in got]


def tools(cfg: dict) -> list[dict]:
    """The read tools a session was given (``cfg["sees"]``), as MCP tool definitions."""
    from ..mcp import TOOLS
    want = cfg.get("sees") or []
    by = {t["name"]: t for t in TOOLS}
    out = [{**by[n], "description": f"(a draft: changes nothing in the model or the world; your steps are recorded as "
                                    f"yours, by your agent) {by[n]['description']}"}
           for n in cfg.get("drafts") or [] if n in by]
    for n in want:
        t = {"query": QUERY, "model_file": FILE, "changes": CHANGES}.get(n) or by.get(n)
        if t is not None:
            out.append({**t, "description": f"(read only) {t['description']}"})
    return out


def _cell(v):
    if isinstance(v, str):
        return v if len(v) <= CELL else v[:CELL] + "…"
    if isinstance(v, (int, float, bool)) or v is None:
        return v
    s = json.dumps(v, default=str)
    return v if len(s) <= CELL else s[:CELL] + "…"


def bounded(r: dict) -> dict:
    """A query's answer as the session is given it: its error, or its columns and at most ``ROWS`` rows (series by
    name and last value), never the page's whole frame."""
    if r.get("error"):
        return {"error": r["error"]}
    out: dict = {"shape": r.get("shape")}
    if isinstance(r.get("rows"), list) and isinstance(r.get("columns"), list):
        out["columns"] = [c.get("name") for c in r["columns"]]
        out["rows"] = [[_cell(x) for x in (row if isinstance(row, list) else [row])] for row in r["rows"][:ROWS]]
        out["total_rows"] = len(r["rows"])
    elif isinstance(r.get("series"), list):
        out["series"] = [{"name": s.get("name") or s.get("key"), "last": (s.get("values") or [None])[-1]
                          if isinstance(s.get("values"), list) else None} for s in r["series"][:ROWS]]
    elif isinstance(r.get("events"), list):
        out["events"] = [{k: _cell(e.get(k)) for k in ("time", "type", "item", "source", "data")} for e in r["events"][:ROWS]]
    else:
        out["answer"] = {k: _cell(v) for k, v in r.items() if k not in ("id", "read_log")}
    return out


class Reader:
    """The read tools on one project: the actions server's own, so what they read is what its valves act on."""

    def __init__(self, project, block: str | None = None):
        self._project = project
        self.block = block
        self.p = project()
        self._live = None

    def live(self):
        if self._live is None:
            from ..web.server import Live
            self._live = Live(self._project())
        return self._live

    def call(self, name: str, args: dict) -> dict:
        p = self._project()
        if name == "query":
            from ..durations import parse_duration
            from ..query.drafter import run_query
            since = parse_duration(str(args.get("since") or "1h"), "since")
            got = run_query(self.live(), p, str(args.get("source") or "model"), str(args.get("text") or ""),
                            "", since, args.get("params") if isinstance(args.get("params"), dict) else None)
            return {"content": [{"type": "text", "text": json.dumps(bounded(got), indent=1, default=str)}],
                    **({"isError": True} if got.get("error") else {})}
        if name == "model_file":
            return self.model_file(p, str(args.get("file") or ""))
        if name == "changes":
            return self.changes(p, str(args.get("by") or ""), int(args.get("n") or 10))
        if name == "try_change":                     # checked as this block's proposal would be: its asks are its own
            from ..numbers import improve as im
            got = im.trial(p, args.get("propose") or {}, by=self.block or "trial")
            return {"content": [{"type": "text", "text": json.dumps(got, indent=1, default=str)}]}
        if name not in READ:
            raise KeyError(name)
        from .. import mcp
        srv = mcp.Server(p.model.spec.root)
        srv.project = lambda: p                     # the same project (its state), not one found again
        return srv.call(name, args or {})

    def model_file(self, p, file: str) -> dict:
        """One of the model's own files (its main file by default), never a file outside the model."""
        from pathlib import Path
        spec = p.model.spec
        main = Path(p.model.path)
        own = {Path(f).resolve() for f in (getattr(spec, "files", None) or [])} | {main.resolve()}
        want = (Path(spec.root) / file).resolve() if file else main.resolve()
        if want not in own:
            names = sorted(str(f.relative_to(Path(spec.root).resolve())) if f.is_relative_to(Path(spec.root).resolve())
                           else str(f) for f in own)
            return {"content": [{"type": "text", "text": f"not one of the model's files ({', '.join(names)})"}],
                    "isError": True}
        return {"content": [{"type": "text", "text": want.read_text()[:MOST_FILE]}]}

    def changes(self, p, by: str, n: int) -> dict:
        from ..numbers import proposals as pr
        xs = sorted(pr.stored(p).values(), key=lambda x: x.get("created") or 0, reverse=True)
        if by:
            xs = [x for x in xs if x.get("made_by") == by]
        out = [{"id": pr.item_of(x["id"]), "title": x.get("title"), "made_by": x.get("made_by"), "kind": x.get("kind"),
                "state": x.get("state"), "why": _cell(x.get("why")),
                "verdict": _cell((x.get("verdict") or {}).get("why")), "verify": _cell(x.get("verify"))}
               for x in xs[:max(1, min(n, 50))]]
        return {"content": [{"type": "text", "text": json.dumps(out, indent=1, default=str)}]}
