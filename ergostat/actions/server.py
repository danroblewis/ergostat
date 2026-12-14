"""The MCP server ergostat runs for a gated session (SPEC §12k): ``python -m ergostat.actions.server``, started by
Claude Code from the session's ``--mcp-config``, ``$ERGOSTAT_SANDBOX`` naming what the session was given. It serves each
action the block may ask for as a tool of that name (its arguments, its description), and ``action_status`` (an action
asked for before, as it stands now). A call is the gate's (``gate.request``): an ``approve`` action waits here for the
owner, up to its ``wait:``, and runs once approved, its output the call's answer; a wait that runs out says the action
is held, and its result goes to the block's next run."""

from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

from .. import __version__
from . import gate as gt
from . import record as rec
from . import sandbox as sb

PROTOCOL = "2025-06-18"
TOOL_USE = "claudecode/toolUseId"      # the tool call's id Claude Code sends in a call's _meta (its transcript's id)


def _text(x, error: bool = False) -> dict:
    out = {"content": [{"type": "text", "text": x if isinstance(x, str) else json.dumps(x, indent=1, default=str)}]}
    return {**out, "isError": True} if error else out


class Server:
    def __init__(self, cfg: dict, session: str | None = None):
        self.cfg, self.session = cfg, session
        self._p = None
        self._stamp = None
        self._reader = None                              # its read tools, on the project as it is (sees.py)

    def project(self):
        from .. import model as mdl
        from .sees import served
        if self._p is not None and served(self.cfg) and mdl.stamp(self._p.model) != self._stamp:
            self._p = None                              # the model changed (a proposal written): its read tools read
        if self._p is None:                             # the model as it is now, never the one the session began with
            if self.cfg.get("metrics"):                 # its read tools (sees:) read the readings where its engine does
                from ..storage import URL_ENV
                os.environ.setdefault(URL_ENV, str(self.cfg["metrics"]))
            from .. import model as mdl
            from ..store import Project
            self._p = Project(mdl.load(Path(self.cfg["root"])), Path(self.cfg["state"]))
            self._stamp = mdl.stamp(self._p.model)
        return self._p

    def spec(self):
        return self.project().model.spec

    def tools(self) -> list[dict]:
        spec = self.spec()
        out = []
        for name in self.cfg.get("actions") or []:
            a = spec.actions.get(name)
            if a is None:
                continue
            gate = {"auto": "it runs at once", "approve": "it is held until the owner approves it, then runs",
                    "deny": "it is denied: never run"}[a.gate] + \
                ("; held or denied when this act is riskier than its class" if a.severity is not None else "")
            out.append({"name": name, "description": f"{a.description or name} (gated: {gate}; its output is the answer). "
                        f"The only way to do this: do not try it any other way.",
                        "inputSchema": {"type": "object", "properties": {k: {"type": "string", "description": v}
                                                                         for k, v in a.args.items()},
                                        "required": list(a.args)}})
        from . import sees
        out += sees.tools(self.cfg)                    # its read tools (sees:), never valves
        if not self.cfg.get("actions"):                # read tools only: nothing asked for to ask after
            return out
        out.append({"name": "action_status", "description": "An action asked for before, as it stands now (held, "
                    "approved, ran with its output, failed, denied), by its id (ergostat.action/...).",
                    "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}})
        return out

    def say(self, a: dict, more: dict | None = None) -> dict:
        r = {**gt.result(a), **(more or {})}
        if a["state"] in ("ran", "failed", "denied"):
            gt.delivered(self.project(), a["id"], "session", session=self.session, run=self.cfg.get("run"),
                         block=self.cfg.get("block"))
        if a["state"] == "requested":
            r["note"] = (f"held for the owner's approval as {a['id']}; it has not run. Go on with what does not need it; "
                         f"action_status tells you if it ran later, and the block's next run is told its result")
        return _text(r, error=a["state"] in ("failed", "denied"))

    def call(self, name: str, args: dict, use: str | None = None) -> dict:
        """``use``: the id Claude Code gave this tool call (``_meta``'s ``claudecode/toolUseId``), recorded with the
        action, so the session's transcript line of the call is known to be this action's (the chat's acted-on lines)."""
        if self.cfg.get("resident") and self.cfg.get("file"):   # a resident's session outlives its runs: the run
            try:                                                # asking is the one its wrapper wrote for this turn
                self.cfg = {**sb.load(self.cfg["file"]), "file": self.cfg["file"]}
            except (OSError, ValueError):
                pass
        p = self.project()
        from . import sees
        if name in sees.served(self.cfg):               # a read tool (sees.py): reads, never acts
            if self._reader is None or self._reader.p is not p:
                self._reader = sees.Reader(lambda: p, self.cfg.get("block"))
            return self._reader.call(name, args or {})
        if name == "action_status":
            a = rec.get(p, str(args.get("id") or ""))
            if a is None or a.get("block") not in (self.cfg.get("blocks") or [self.cfg.get("block")]):
                return _text(f"no action {args.get('id')!r} of this block", error=True)
            return self.say(a)
        if name not in (self.cfg.get("actions") or []):
            return _text(f"no action {name!r} for this session", error=True)
        spec = self.spec()
        refused = self.not_held(spec, args or {})
        if refused:
            return _text(refused, error=True)
        ctx = {k: self.cfg.get(k) for k in ("block", "run", "item", "workdir", "branch", "lease")}
        route = (self.cfg.get("routes") or {}).get(name)
        if isinstance(route, dict):                     # a resident agent's session filling several blocks: the act is
            ctx.update({k: route.get(k) for k in ("block", "run", "item")})   # the block's whose valve it is
        ctx["session"] = self.session
        if use:
            ctx["tool_use"] = use
        try:
            a = gt.request(p, spec, name, args or {}, ctx)
        except gt.GateError as e:
            return _text(str(e), error=True)
        t = rec.get(p, a["reshaped_to"]) if a.get("reshaped_to") else None
        full, a = (a, t) if t is not None else (None, a)   # reshaped: answered by the smaller act, the full one held
        if a["state"] == "requested":
            a = gt.wait(p, spec, a["id"], spec.actions[a["action"]].wait)
        return self.say(a, full and {"full": {**gt.result(full), "note": f"{full['action']} is held for the owner as "
                                              f"{full['id']}; {a['action']} was asked for in its place"}})

    def not_held(self, spec, args: dict) -> str | None:
        """A session of a resident of many (its sandbox names its ``holds``): an action whose arguments name an item
        of the resident's materialization it does not hold is refused (docs/proposals/re-entrant-residents.md 4.3). Items
        of other materializations pass: the valves the owner granted decide what may change them."""
        holds = self.cfg.get("holds")
        proj = self.cfg.get("materialization")
        k = spec.items.get(proj) if proj and holds is not None else None
        if k is None:
            return None
        for v in args.values():
            if isinstance(v, str) and k.matches(v.strip()) and v.strip() not in holds:
                return (f"refused: {v.strip()} is held by another session of {self.cfg.get('resident')}, not this one "
                        f"(you hold: {', '.join(holds) or 'nothing'}); act only on the items you hold")
        return None

    def handle(self, msg: dict) -> dict | None:
        mid, method = msg.get("id"), msg.get("method", "")
        if mid is None:
            return None
        try:
            if method == "initialize":
                result = {"protocolVersion": (msg.get("params") or {}).get("protocolVersion") or PROTOCOL,
                          "capabilities": {"tools": {}}, "serverInfo": {"name": "ergostat-actions", "version": __version__},
                          "instructions": "The outward acts this session may ask for (push, open a pull request, move a "
                                          "ticket, post a message), each gated: it runs only as its gate lets it. They "
                                          "are the only way to make these acts here."}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": self.tools()}
            elif method == "tools/call":
                params = msg.get("params") or {}
                try:
                    meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
                    use = meta.get(TOOL_USE)
                    result = self.call(params.get("name", ""), params.get("arguments") or {},
                                       use if isinstance(use, str) and use else None)
                except Exception as e:
                    result = _text(f"{type(e).__name__}: {e}", error=True)
            else:
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"no method {method}"}}
        except Exception as e:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": f"{type(e).__name__}: {e}"}}
        return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve(cfg: dict, session: str | None = None, inp=None, out=None) -> int:
    """Line by line; a tool call answered on a thread of its own (it may wait for the owner), so the server goes on
    answering meanwhile."""
    inp, out = inp or sys.stdin, out or sys.stdout
    s = Server(cfg, session)
    lock = threading.Lock()
    calls: list[threading.Thread] = []

    def send(reply: dict | None) -> None:
        if reply is not None:
            with lock:
                out.write(json.dumps(reply, default=str) + "\n")
                out.flush()
    for line in inp:
        if not line.strip():
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "not JSON"}})
            continue
        if not isinstance(msg, dict):
            continue
        if msg.get("method") == "tools/call":
            t = threading.Thread(target=lambda m=msg: send(s.handle(m)), daemon=True)
            t.start()
            calls.append(t)
        else:
            send(s.handle(msg))
    for t in calls:
        t.join()
    return 0


def main() -> int:
    f = os.environ.get("ERGOSTAT_SANDBOX")
    if not f:
        print("ergostat.actions.server: $ERGOSTAT_SANDBOX names the session's sandbox file", file=sys.stderr)
        return 2
    return serve({**sb.load(f), "file": f}, os.environ.get("ERGOSTAT_SESSION") or None)


if __name__ == "__main__":
    sys.exit(main())
