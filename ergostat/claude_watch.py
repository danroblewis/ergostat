"""Claude Code's own sessions, subagents and workflows, as session items (docs/proposals/claude-code-watch.md).

A collector the owner names in their model (nothing watches anything of its own accord: invariant 12), run as a
daemon: ``python -m ergostat.claude_watch --root DIR``. It reads Claude Code's transcripts folder **read-only** (it
never writes there), each file from where it left off (its place kept in ``--state``), and prints events (the daemon
protocol's own events, SPEC §9.7, ``{"event", "item", "data"}``) onto items of the built-in ``session`` materialization.

What Claude Code writes, beside each session's transcript ``<folder>/<session-id>.jsonl``:

- ``<session-id>/subagents/agent-<id>.jsonl`` and ``agent-<id>.meta.json`` (``agentType``, ``description``,
  ``model``, ``spawnDepth``, ``finished``, and, at depth 2 or more, ``parentAgentId``);
- ``<session-id>/workflows/wf_*.json``, a workflow's journal (its phases, its agents and their states), and its
  agents' transcripts under ``<session-id>/subagents/workflows/<run>/``.

The items:

- a session, ``session/cc-<sid8>``: ``observed_as: claude-code``, its title, workdir, model;
- a subagent, ``session/cc-<sid8>-<agent10>``: ``observed_as: subagent``, ``parent`` (the relation; its inverse
  ``subagents``; a count by it reads the one id it holds), ``depth``, ``agent_type``, ``description``,
  ``prompt`` (its first line), ``model``;
- a workflow, ``session/cc-<sid8>-wf-<run8>``: ``observed_as: workflow``, its ``workflow`` name, ``phases``, its
  agents (each a subagent item whose ``parent`` is the workflow, with its ``phase`` and ``label``).

Claude Code writes a workflow's journal only when the workflow ends: until then the workflow item is made from its
agents' folder alone (its name the run's id), and the journal, when it comes, corrects it and its agents (their
phase and label). Whatever a first look got wrong or did not know yet (that journal, a first line with no time, a
model the meta says is ``inherit``) is corrected by a ``session.progress`` carrying only the changed fields.

Each is ``session.started`` (``how: observed``) when first seen, and ``session.ran`` when it ended (a subagent whose
meta says finished, a workflow whose journal says so, or any file that has not grown for ``--idle``), with
``turns``, ``tokens_in``, ``tokens_out``, ``cost_usd`` (priced from each assistant message's usage by
``costs/prices.py``: an estimate, never charged to any budget: observed sessions are no run of a block),
``seconds``, ``outcome`` (one word whoever said it: ``finished``, ``failed`` or ``stopped``; ``idle`` when the
watcher only saw it go quiet) and ``said`` (its last words); a workflow's turns and cost are its agents'. A session that grows again is ``session.started`` again
(``how: again``). While it runs, ``session.progress`` says its turns, tokens and cost (at most every ``--progress``).

Bounds: ``--root`` is one project's folder; Claude Code's whole ``projects`` folder is refused unless ``--all`` is
given. ``--since`` (files changed within it) and ``--most`` (sessions, the newest kept). No transcript is copied:
only the tree, the tokens, the cost and short heads (``prompt``, ``said``, 300 characters)."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

HEAD = 300                       # characters kept of a prompt or of the last words
SEEN = 16                        # assistant message ids kept per file (a message split over lines, counted once)
TS = re.compile(rb'"timestamp":\s*"([^"]+)"')
SAYS = re.compile(rb'"type":\s*"(?:assistant|user|ai-title|custom-title|agent-name|derived-from|continued-in|system)"')
OWN = "claude-sessions.jsonl"    # in ergostat's state folder: the sessions ergostat itself started (sessionlog.Kept)
CAP = 20 * 1024 * 1024 - 4096    # bytes of one copied transcript (--transcripts), as sessionlog keeps its own


def _dur(text: str) -> float:
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([smhd]?)\s*", str(text))
    if not m:
        raise argparse.ArgumentTypeError(f"{text!r}: a duration, like 90s, 10m, 2d")
    return float(m.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}[m.group(2)]


def _epoch(ts: str | None) -> float | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _time(t: float | None) -> float | None:
    """A time as the page reads one: seconds since the epoch."""
    return round(float(t), 3) if t else None


def _head(text: str) -> str:
    text = " ".join(str(text or "").split())
    return text[:HEAD] + ("…" if len(text) > HEAD else "")


def _first_line(text: str) -> str:
    for line in str(text or "").splitlines():
        if line.strip():
            return _head(line.strip())
    return ""


def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text")
    return ""


class Reader:
    """One transcript read on from where it left off: its turns, tokens by model, first prompt, last words, times."""

    @staticmethod
    def fresh() -> dict:
        return {"off": 0, "size": 0, "mtime": 0.0, "turns": 0, "models": {}, "prompt": "", "said": "", "title": "",
                "first": None, "last": None, "cwd": "", "ids": [], "stop": "", **Reader.more()}

    @staticmethod
    def more() -> dict:
        """What later formats add (a place kept by an older watcher lacks them): a title the owner gave in the
        transcript (``custom-title``), its agent name, the session it was derived from (``derived-from``: by a
        subprocess, a resume or a compaction) and the one it continued in, and how many times it was compacted."""
        return {"custom": "", "agent_name": "", "derived": None, "continued_in": "", "compactions": 0}

    @staticmethod
    def read(path: Path, agg: dict) -> bool:
        """New complete lines folded into ``agg``; True when the file grew."""
        try:
            st = path.stat()
        except OSError:
            return False
        for k, v in Reader.more().items():
            agg.setdefault(k, v)
        if st.st_size < agg["off"]:                  # replaced or cut: read again from its start
            agg.update(Reader.fresh())
        if st.st_size == agg["off"]:
            agg["mtime"] = st.st_mtime
            return False
        with open(path, "rb") as f:
            f.seek(agg["off"])
            data = f.read()
        end = data.rfind(b"\n")
        if end < 0:
            return False
        for raw in data[:end].split(b"\n"):
            Reader.line(raw, agg)
        agg["off"] += end + 1
        agg["size"], agg["mtime"] = st.st_size, st.st_mtime
        return True

    @staticmethod
    def line(raw: bytes, agg: dict) -> None:
        if not raw.strip():
            return
        m = TS.search(raw[:400]) or TS.search(raw[-400:])
        t = _epoch(m.group(1).decode()) if m else None
        if t:
            agg["first"] = agg["first"] or t
            agg["last"] = max(agg["last"] or t, t)
        # only the lines that say something are parsed whole: the rest (requests, attachments, records) is skipped
        if not SAYS.search(raw):
            return
        try:
            d = json.loads(raw)
        except ValueError:
            return
        kind = d.get("type")
        if agg.get("cc") is not None:                # --objects: the objects it holds, its phase (claude_objects.py)
            from . import claude_objects
            claude_objects.label(d, agg["cc"])
        if kind == "ai-title" and d.get("aiTitle"):
            agg["title"] = _head(d["aiTitle"])
            return
        if kind == "custom-title" and d.get("customTitle"):      # the owner's own title, said in the transcript
            agg["custom"] = _head(d["customTitle"])
            return
        if kind == "agent-name" and d.get("agentName"):
            agg["agent_name"] = _head(d["agentName"])
            return
        if kind == "derived-from":                               # {"sessions": [{"id", "via": subprocess|resume|compact}]}
            src = next((x for x in d.get("sessions") or [] if isinstance(x, dict) and x.get("id")), None)
            if src and not agg.get("derived"):
                agg["derived"] = [str(src["id"]), str(src.get("via") or "")]
            return
        if kind == "continued-in" and d.get("continuedInSessionId"):
            agg["continued_in"] = str(d["continuedInSessionId"])
            return
        if kind == "system":
            if d.get("subtype") == "compact_boundary":
                agg["compactions"] = agg.get("compactions", 0) + 1
            return
        agg["cwd"] = agg["cwd"] or str(d.get("cwd") or "")
        msg = d.get("message") if isinstance(d.get("message"), dict) else {}
        if kind == "user" and not agg["prompt"] and not d.get("isMeta") and not d.get("isCompactSummary"):
            text = _text_of(msg.get("content"))
            if text.strip() and not text.lstrip().startswith("<"):
                agg["prompt"] = _head(text)
        if kind != "assistant":
            return
        text = _text_of(msg.get("content"))
        if text.strip():
            agg["said"] = _head(text)
        agg["stop"] = str(msg.get("stop_reason") or agg["stop"])
        mid = msg.get("id")
        if mid and mid in agg["ids"]:                # a message split over lines repeats its usage: counted once
            return
        if mid:
            agg["ids"] = (agg["ids"] + [mid])[-SEEN:]
        agg["turns"] += 1
        u = msg.get("usage") if isinstance(msg.get("usage"), dict) else {}
        model = str(msg.get("model") or "unknown")
        if model.startswith("<"):                    # (a synthetic message of the harness's)
            return
        t = agg["models"].setdefault(model, {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0,
                                             "cache_write_1h": 0})
        cc = u.get("cache_creation") if isinstance(u.get("cache_creation"), dict) else {}
        for k, src in (("input", "input_tokens"), ("output", "output_tokens"), ("cache_read", "cache_read_input_tokens"),
                       ("cache_write", "cache_creation_input_tokens")):
            v = u.get(src)
            t[k] += int(v) if isinstance(v, int | float) else 0
        v = cc.get("ephemeral_1h_input_tokens")
        t["cache_write_1h"] += int(v) if isinstance(v, int | float) else 0


def totals(agg: dict) -> dict:
    """Turns, tokens and the estimated cost of what a file said so far."""
    from .costs import prices
    tin = sum(t["input"] + t["cache_read"] + t["cache_write"] for t in agg["models"].values())
    tout = sum(t["output"] for t in agg["models"].values())
    cost, unpriced = 0.0, False
    for m, t in agg["models"].items():
        c = prices.estimate(m, t)
        if c is None:
            unpriced = unpriced or any(t.values())
        else:
            cost += c
    out = {"turns": agg["turns"], "tokens_in": tin, "tokens_out": tout,
           "cost_usd": round(cost, 4) if not (unpriced and not cost) else None, "cost_how": "estimated"}
    if agg["first"] and agg["last"]:
        out["seconds"] = round(agg["last"] - agg["first"], 1)
    return out


class Watch:
    def __init__(self, root: Path, state: Path, since: float, most: int, idle: float, progress: float,
                 all_: bool = False, now=time.time, emit=None, own: Path | None = None, transcripts: Path | None = None,
                 others: list[Path] | None = None, home: Path | None = None, objects: bool = False):
        self.objects = objects
        self.root, self.state_path, self.since, self.most = root, state, since, most
        self.own_path, self.transcripts = own, transcripts
        self.own: dict[str, str] = {}
        self.own_off = 0
        # every other model's sessions on this machine (each start also listed in $ERGOSTAT_HOME/claude-sessions.jsonl):
        # never recorded here at all, nor their subagents: their own model records them
        self.others = [o for o in (others or []) if o != own]
        self.home = home       # ergostat's home: its own list and each model's state folder's (sessions started before
        #                        the home's list was kept), looked for again each look
        self.foreign: set[str] = set()
        self.others_off: dict[str, int] = {}
        self.idle, self.progress, self.all, self.now = idle, progress, all_, now
        self.emit = emit or (lambda line: print(json.dumps(line), flush=True))
        try:
            self.st = json.loads(state.read_text())
        except (OSError, ValueError):
            self.st = {}
        self.st.setdefault("files", {})
        self.st.setdefault("items", {})

    # ---- where things are

    def projects(self) -> list[Path]:
        """One project's folder; Claude Code's whole projects folder only with ``--all``."""
        if not self.root.is_dir():                   # not there yet (nothing has run): looked for again next time
            if not getattr(self, "said_missing", False):
                print(f"claude_watch: {self.root} is not a folder (yet)", file=sys.stderr, flush=True)
                self.said_missing = True
            return []
        if any(self.root.glob("*.jsonl")):
            return [self.root]
        inner = [d for d in self.root.iterdir() if d.is_dir() and any(d.glob("*.jsonl"))]
        if inner and not self.all:
            raise SystemExit(f"claude_watch: {self.root} is Claude Code's whole projects folder: name one project's "
                             "folder (one of its subfolders), or give --all to watch every project in it")
        return inner

    def sessions(self) -> list[Path]:
        now = self.now()
        found = []
        for proj in self.projects():
            for f in proj.glob("*.jsonl"):
                try:
                    m = max([f.stat().st_mtime, *(p.stat().st_mtime for p in (proj / f.stem).glob("**/*")
                                                   if p.is_file())])
                except (OSError, ValueError):
                    continue
                if now - m <= self.since:
                    found.append((m, f))
        found.sort(reverse=True)
        return [f for _, f in found[: self.most]]

    # ---- one look

    def read_own(self) -> None:
        """The sessions ergostat itself started (``sessionlog.Kept`` writes each one's id and item to ``OWN`` in its
        state folder before it starts): never recorded again; their subagents' ``parent`` is ergostat's own item.
        Every other model's (``OWN`` in ``$ERGOSTAT_HOME``): never recorded here, nor their subagents."""
        if self.own_path is not None:
            for d in self._read_on(self.own_path, "own"):
                self.own[str(d["sid"])] = str(d["item"])
        found = list(self.others)
        if self.home is not None:
            found += [self.home / OWN, *sorted(self.home.glob(f"*/{OWN}"))]
        for o in dict.fromkeys(found):
            if self.own_path is not None and o.resolve() == self.own_path.resolve():
                continue
            for d in self._read_on(o, str(o)):
                self.foreign.add(str(d["sid"]))

    def _read_on(self, path: Path, key: str) -> list[dict]:
        off = self.own_off if key == "own" else self.others_off.get(key, 0)
        try:
            with open(path, "rb") as fh:                   # (read on from where it left off: it only grows)
                fh.seek(off)
                chunk = fh.read()
        except OSError:
            return []
        end = chunk.rfind(b"\n")
        if end < 0:
            return []
        if key == "own":
            self.own_off += end + 1
        else:
            self.others_off[key] = off + end + 1
        out = []
        for line in chunk[:end].decode(errors="replace").splitlines():
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict) and d.get("sid") and d.get("item"):
                out.append(d)
        return out

    def item_of(self, sid: str) -> str:
        """A session's item: ergostat's own when it started it, else the watcher's ``session/cc-<sid8>``."""
        return self.own.get(sid) or f"session/cc-{sid[:8]}"

    def look(self) -> int:
        """Every session's files read on; the events their news makes printed. The number printed."""
        n = 0
        self.read_own()
        for f in self.sessions():
            n += self.session(f)
        self.save()
        return n

    def save(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.st))
        os.replace(tmp, self.state_path)

    def agg(self, path: Path) -> tuple[dict, bool]:
        key = str(path)
        a = self.st["files"].setdefault(key, Reader.fresh())
        if self.objects and a.get("cc") is None:
            from . import claude_objects
            a["cc"] = claude_objects.fresh()
        return a, Reader.read(path, a)

    def news(self, item: str, aggs: list[dict]) -> int:
        """``--objects``: what each of an item's transcripts did to the objects it holds, and its process's phase, as
        events (claude_objects.py), its items named for this one; once it has ended, what it left open and how."""
        if not self.objects:
            return 0
        from . import claude_objects as co
        s = self.st["items"].get(item) or {}
        owner = item.split("/", 1)[-1]
        n = 0
        for a in aggs:
            cc = a.get("cc")
            if cc is None:
                continue
            if s.get("ended"):
                co.ended(cc)
            elif cc.get("closed"):                   # started again: what it leaves is said again when it ends
                cc["closed"] = False
            for event, it, data in cc["news"]:
                data = {k: (item if v == "{session}" else v) for k, v in data.items()}
                self.emit({"event": event, "item": it.replace("{owner}", owner), "data": data})
                n += 1
            cc["news"] = []
        return n

    def session(self, f: Path) -> int:
        sid = f.stem
        own = sid in self.own
        if not own and sid in self.foreign:          # another model's session: that model records it
            return 0
        item = self.item_of(sid)
        a, grew = self.agg(f)
        title = a.get("custom") or a["title"]
        try:
            title = json.loads((f.parent / sid / "custom-title.json").read_text()).get("customTitle") or title
        except (OSError, ValueError, AttributeError):
            pass
        static = {"observed_as": "claude-code", "agent_kind": "ai", "session_id": sid, "workdir": a["cwd"],
                  "title": _head(title or a["prompt"]), "prompt": _first_line(a["prompt"]),
                  "model": _main_model(a), "started_at": _time(a["first"]), "agent_name": a.get("agent_name"),
                  "compactions": a.get("compactions") or None,
                  "continued_in": self.item_of(a["continued_in"]) if a.get("continued_in") else None}
        if a.get("derived") and a["derived"][0] != sid:    # (a compacted or resumed session that kept its id names
            src, via = a["derived"]                           # itself: derived from nothing else)
            # (derived-from: a session started by another's subprocess is its child; one resumed or compacted into a
            # new id continues the session it came from: said, not made its parent)
            static.update(derived_from=self.item_of(src), derived_via=via)
            if via == "subprocess":
                static.update(parent=[self.item_of(src)])
        n = 0 if own else self.item(item, {**static, **self.copied(item, [f])}, a, grew, finished=False)
        if not own:
            n += self.news(item, [a])
        sub = f.parent / sid / "subagents"
        # a workflow's runs: its journal (wf_*.json, written by Claude Code only when the workflow ends), or, while it
        # runs, its agents' folder and live journal.jsonl: either makes the workflow item, so its agents are under it from their first look
        wfs: dict[str, dict] = {}
        for j in sorted((f.parent / sid / "workflows").glob("wf_*.json")):
            try:
                doc = json.loads(j.read_text())
            except (OSError, ValueError):
                continue
            if isinstance(doc, dict):
                wfs[str(doc.get("runId") or j.stem)] = {"journal": doc}
        for d in sorted((sub / "workflows").glob("*")):
            if d.is_dir():
                wfs.setdefault(d.name, {"journal": None})
                wfs[d.name]["live"] = _live_journal(d / "journal.jsonl")
        for run, w in wfs.items():
            n += self.workflow_start(item, sid, run, w)
        # one agent may have two files: a workflow's agent sent to the background goes on in subagents/ under the same
        # id (its first part under subagents/workflows/<run>/): one item, its turns and cost both files'
        metas: dict[str, list[Path]] = {}
        for meta in sorted(sub.glob("workflows/*/agent-*.meta.json")) + sorted(sub.glob("agent-*.meta.json")):
            metas.setdefault(meta.name.removeprefix("agent-").removesuffix(".meta.json"), []).append(meta)
        for aid, paths in metas.items():
            n += self.subagent(item, sid, paths, wfs)
        for w in wfs.values():
            n += self.workflow_end(w)
        return n

    @staticmethod
    def wf_item(sid: str, run: str) -> str:
        return f"session/cc-{sid[:8]}-wf-{run.removeprefix('wf_')[:8]}"

    def workflow_start(self, parent: str, sid: str, run: str, w: dict) -> int:
        """A workflow's item started (from its journal, or from its agents' folder alone), and what its journal says
        sent as a correction once it is written."""
        j = w["journal"] or {}
        w["item"] = item = self.wf_item(sid, run)
        w["entries"] = {str(e.get("agentId")): e for e in j.get("workflowProgress") or []
                        if isinstance(e, dict) and e.get("type") == "workflow_agent" and e.get("agentId")} \
            or dict(w.get("live") or {})             # (no journal yet: its live journal.jsonl, while it runs)
        w["name"] = str(j.get("workflowName") or run)
        w["aggs"] = []
        start = (j.get("startTime") or 0) / 1000 or _epoch(j.get("timestamp"))
        w["start"] = start
        static = {"observed_as": "workflow", "agent_kind": "program", "parent": [parent],
                  "depth": 1, "workflow": w["name"], "run_id": run, "description": _head(j.get("summary") or ""),
                  "phases": [str(p.get("title")) for p in j.get("phases") or [] if isinstance(p, dict)],
                  "agents": len(w["entries"]) or int(j.get("agentCount") or 0) or None,
                  "started_at": _time(start)}
        static = _clean(static)
        s = self.st["items"].setdefault(item, {"started": False, "ended": False})
        if not s["started"]:
            self.emit({"event": "session.started", "item": item, "data": {"how": "observed", **static}})
            s.update(started=True, static=static)
            return 1
        return self.correct(item, s, static)

    def workflow_end(self, w: dict) -> int:
        """A workflow's end: its journal's status, or, with no journal yet, every agent of it ended and quiet past
        --idle. Its turns and cost are its agents' (an estimate from their tokens)."""
        item, j, aggs = w["item"], w["journal"], w["aggs"]
        s = self.st["items"][item]
        n, now = 0, self.now()
        if not s.get("static", {}).get("started_at"):
            firsts = [a["first"] for _, a in aggs if a["first"]]
            if firsts:
                n += self.correct(item, s, {"started_at": _time(min(firsts))})
        if j:
            status = str(j.get("status") or "running")
            done = status not in ("running", "pending", "queued")
            outcome = WF_OUT.get(status, status)
        else:
            quiet = aggs and all(self.st["items"].get(i, {}).get("ended") for i, _ in aggs) and \
                all(now - (a["mtime"] or now) >= self.idle for _, a in aggs)
            done, outcome = bool(quiet), "idle"
        if not done or (s["ended"] and s.get("outcome") == outcome):
            return n
        tot = [totals(a) for _, a in aggs]
        costs = [t["cost_usd"] for t in tot if t["cost_usd"] is not None]
        start = w["start"] or min((a["first"] for _, a in aggs if a["first"]), default=None)
        last = max((a["last"] for _, a in aggs if a["last"]), default=None)
        secs = (j.get("durationMs") or 0) / 1000 if j else 0
        end = {"outcome": outcome, "turns": sum(t["turns"] for t in tot), "cost_usd": round(sum(costs), 4) if costs else None,
               "seconds": round(secs or ((last - start) if start and last else 0), 1) or None,
               "tokens": int(j.get("totalTokens") or 0) if j else None,
               "tool_uses": int(j.get("totalToolCalls") or 0) if j else None, "said": _head(j.get("summary") or "") if j else None,
               "ended_at": _time(start + secs) if start and secs else _time(last),
               **({"why": f"no journal, and its agents quiet for {int(self.idle)} s"} if outcome == "idle" else {})}
        self.emit({"event": "session.ran", "item": item, "data": {k: v for k, v in end.items() if v not in (None, "")}})
        s.update(ended=True, outcome=outcome)
        return n + 1

    def subagent(self, session: str, sid: str, paths: list[Path], wfs: dict) -> int:
        metas = []
        for mp in paths:
            try:
                m = json.loads(mp.read_text())
            except (OSError, ValueError):
                continue
            if isinstance(m, dict):
                metas.append((mp, m))
        if not metas:
            return 0
        meta_path, meta = metas[0]                   # the workflow's, when it has one: its description, model, phase
        later = metas[-1][1]                         # where it went on (the background), when it has two files
        aid = meta_path.name.removeprefix("agent-").removesuffix(".meta.json")
        item = f"session/cc-{sid[:8]}-{aid[:10]}"
        files = [mp.with_name(f"agent-{aid}.jsonl") for mp, _ in metas]
        got = [self.agg(x) for x in files]
        a, grew = (got[0] if len(got) == 1 else (_merged([g for g, _ in got]), any(g for _, g in got)))
        run = meta_path.parent.name if meta_path.parent.parent.name == "workflows" else None
        w = wfs.get(run) if run else None
        entry, parent = {}, session
        if w:
            parent, entry = w["item"], w["entries"].get(aid) or {}
            w["aggs"].append((item, a))
        elif meta.get("parentAgentId"):
            parent = f"session/cc-{sid[:8]}-{str(meta['parentAgentId'])[:10]}"
        depth = int(meta.get("spawnDepth") or 1) + (1 if run else 0)
        model = str(meta.get("model") or "")
        if model in ("", "inherit"):                 # (the meta says inherit: the model its transcript names)
            model = _main_model(a) or str(entry.get("model") or "") or model
        static = {"observed_as": "subagent", "agent_kind": "ai", "parent": [parent],
                  "depth": depth, "agent_type": str(meta.get("agentType") or ""),
                  "description": _head(meta.get("description") or entry.get("label") or ""),
                  "model": model, "prompt": _first_line(a["prompt"]),
                  "agent_id": aid, "started_at": _time(a["first"] or (entry.get("startedAt") or 0) / 1000 or None)}
        if run:
            static.update({"workflow": w["name"] if w else run, "run_id": run,
                           "phase": str(meta.get("workflowPhase") or entry.get("phaseTitle") or ""),
                           "label": str(entry.get("label") or meta.get("description") or "")})
        if len(metas) > 1:
            static["files"] = len(metas)
        static.update(self.copied(item, files))
        state = str(entry.get("state") or "")
        if any(m.get("stoppedByUser") for _, m in metas):
            outcome = "stopped"
        elif len(metas) > 1:                         # went on in the background: its later meta says when it ended
            outcome = "finished" if later.get("finished") else None
        elif state:
            outcome = WF_OUT.get(state) or (state if state not in ("running", "pending", "queued") else None)
        else:
            outcome = "finished" if meta.get("finished") else None
        n = self.item(item, static, a, grew, finished=bool(outcome), outcome=outcome)
        return n + self.news(item, [g for g, _ in got])

    def copied(self, item: str, files: list[Path]) -> dict:
        """``--transcripts``: each file's new complete lines copied to ``<transcripts>/<item>.jsonl`` (as the owner
        chose: nothing is scrubbed, since ergostat gave these sessions nothing to scrub), at most ``CAP`` bytes; the
        item's ``transcript`` names the copy, so the engine's transcript reader records its lines as ``claude.*``
        events about the item. Without it nothing is copied."""
        if self.transcripts is None:
            return {}
        dest = self.transcripts / f"{item.split('/', 1)[-1]}.jsonl"
        places = self.st.setdefault("copies", {})
        for src in files:
            key = f"{src}>{dest}"
            off = int(places.get(key, 0))
            try:
                with open(src, "rb") as fh:
                    fh.seek(off)
                    chunk = fh.read()
            except OSError:
                continue
            end = chunk.rfind(b"\n")
            if end < 0:
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            size = dest.stat().st_size if dest.exists() else 0
            with open(dest, "ab") as out:
                for raw in chunk[:end].split(b"\n"):
                    if not raw.strip() or size >= CAP:
                        continue
                    data = raw.strip() + b"\n"
                    if size + len(data) > CAP:
                        data = (json.dumps({"type": "system", "subtype": "truncated", "note": f"the transcript passed "
                                            f"{CAP} bytes: the rest was not copied"}) + "\n").encode()
                    out.write(data)
                    size += len(data)
            places[key] = off + end + 1
        return {"transcript": f"file:{dest.resolve()}"} if dest.exists() else {}

    # ---- the events

    def correct(self, item: str, s: dict, static: dict) -> int:
        """What was sent when it started, corrected when it changes (a workflow's journal written at its end, a first
        timestamp read after the first look, a model read from the transcript): a ``session.progress`` with only the
        changed fields (the session materialization keeps each field's last value)."""
        sent = s.setdefault("static", {})
        changed = {k: v for k, v in static.items() if sent.get(k) != v}
        if not changed:
            return 0
        self.emit({"event": "session.progress", "item": item, "data": changed})
        sent.update(changed)
        return 1

    def item(self, item: str, static: dict, a: dict, grew: bool, finished: bool, outcome: str | None = None) -> int:
        """A session's or subagent's events: started once, progress while it runs, ran when it ended, started again
        when it grows after; what it started with corrected when it changes."""
        s = self.st["items"].setdefault(item, {"started": False, "ended": False, "at": 0.0, "progress": 0.0})
        n, now = 0, self.now()
        static = _clean(static)
        if not s["started"]:
            self.emit({"event": "session.started", "item": item,
                       "data": {"how": "observed", **static,
                                "started_at": static.get("started_at") or _time(a["mtime"])}})
            # (a started_at that is the file's time only, no line's: not kept as sent, so a line's time corrects it)
            s.update(started=True, ended=False, at=a["off"], progress=now, static=dict(static))
            n += 1
        else:
            n += self.correct(item, s, static)
            if s["ended"] and a["off"] > s["at"] and grew:
                self.emit({"event": "session.started", "item": item, "data": {"how": "again"}})
                s.update(ended=False, progress=now)
                n += 1
        quiet = now - (a["mtime"] or now) >= self.idle
        if not s["ended"] and (finished or (quiet and a["off"])):
            out = outcome or ("idle" if quiet else "finished")
            self.emit({"event": "session.ran", "item": item,
                       "data": {**self.delta(s, totals(a)), "outcome": out, "said": a["said"], "ended_at": _time(a["last"]),
                                **({"why": f"no news for {int(self.idle)} s"} if out == "idle" else {})}})
            s.update(ended=True, at=a["off"], outcome=out)
            n += 1
        elif s["ended"] and outcome and outcome != s.get("outcome"):
            # (ended quiet, then its workflow's journal said how: done, failed or stopped)
            self.emit({"event": "session.progress", "item": item, "data": {"outcome": outcome}})
            s["outcome"] = outcome
            n += 1
        elif not s["ended"] and grew and now - s["progress"] >= self.progress:
            self.emit({"event": "session.progress", "item": item, "data": self.delta(s, totals(a))})
            s["progress"] = now
            n += 1
        return n

    @staticmethod
    def delta(s: dict, t: dict) -> dict:
        """The session materialization sums ``tokens_in`` and ``tokens_out`` (as a transcript's lines add them): each event
        carries what is new since the last one this item was given, never the running total again."""
        sent = s.setdefault("sent", {"tokens_in": 0, "tokens_out": 0})
        out = dict(t)
        for k in ("tokens_in", "tokens_out"):
            out[k] = max(0, int(t.get(k) or 0) - int(sent.get(k) or 0))
            sent[k] = int(t.get(k) or 0)
        return out


# the one word for how each ended, whoever said it (a subagent's meta, a workflow's journal, a workflow agent's state):
# finished, failed or stopped; idle (said by the watcher) is a file quiet past --idle with nothing said
WF_OUT = {"completed": "finished", "complete": "finished", "done": "finished", "succeeded": "finished",
          "finished": "finished", "failed": "failed", "error": "failed", "errored": "failed", "cancelled": "stopped",
          "canceled": "stopped", "killed": "stopped", "stopped": "stopped", "aborted": "stopped"}


def _live_journal(path: Path) -> dict:
    """A running workflow's ``journal.jsonl`` (Claude Code writes it as the workflow runs, its ``wf_*.json`` only at its
    end): each agent's label and phase from its ``started`` line, and ``completed`` once its ``result`` line is
    written; shaped as the end journal's ``workflowProgress`` entries."""
    out: dict[str, dict] = {}
    try:
        text = path.read_text(errors="replace")
    except OSError:
        return out
    for line in text.splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        aid = str(d.get("agentId") or "") if isinstance(d, dict) else ""
        if not aid:
            continue
        e = out.setdefault(aid, {"agentId": aid})
        if d.get("type") == "started":
            e.update({k: v for k, v in (("label", d.get("label")), ("phaseTitle", d.get("phase"))) if v})
            e.setdefault("state", "running")
        elif d.get("type") == "result":
            e["state"] = "completed"
    return out


def _merged(aggs: list[dict]) -> dict:
    """One agent's two files read as one: its turns and tokens summed, its first and last times, its first prompt
    and its last words (the later file's)."""
    out = Reader.fresh()
    order = sorted(aggs, key=lambda a: a["first"] or 0)
    for a in order:
        out["turns"] += a["turns"]
        out["off"] += a["off"]
        out["mtime"] = max(out["mtime"], a["mtime"] or 0)
        for m, t in a["models"].items():
            acc = out["models"].setdefault(m, dict.fromkeys(t, 0))
            for k, v in t.items():
                acc[k] = acc.get(k, 0) + v
        firsts = [x for x in (out["first"], a["first"]) if x]
        out["first"] = min(firsts) if firsts else None
        out["last"] = max([x for x in (out["last"], a["last"]) if x], default=None)
        out["prompt"] = out["prompt"] or a["prompt"]
        out["cwd"] = out["cwd"] or a["cwd"]
        out["said"] = a["said"] or out["said"]
    return out


def _clean(d: dict) -> dict:
    return {k: v for k, v in d.items() if v not in (None, "", [])}


def _main_model(a: dict) -> str | None:
    """The model that said the most in a transcript."""
    return next(iter(sorted(a["models"], key=lambda m: -a["models"][m]["output"])), None)


def _stop_on_stdin() -> None:
    """The daemon protocol: ``{"op": "stop"}`` or standard input closed ends it."""
    def run():
        for line in sys.stdin:
            if '"stop"' in line:
                break
        os._exit(0)
    threading.Thread(target=run, daemon=True).start()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m ergostat.claude_watch", description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", required=True, help="one Claude Code project's folder (~/.claude/projects/<folder>), "
                                                   "read-only")
    ap.add_argument("--all", action="store_true", help="--root is Claude Code's whole projects folder: watch them all")
    ap.add_argument("--state", default=".state/claude_watch.json", help="where its place in each file is kept")
    ap.add_argument("--since", type=_dur, default=_dur("2d"), help="sessions whose files changed within this (2d)")
    ap.add_argument("--most", type=int, default=200, help="sessions watched at most, the newest (200)")
    ap.add_argument("--idle", type=_dur, default=_dur("10m"), help="a file still this long has ended (10m)")
    ap.add_argument("--progress", type=_dur, default=_dur("1m"), help="a running one's progress at most this often")
    ap.add_argument("--every", type=_dur, default=_dur("5s"), help="seconds between looks (5s)")
    ap.add_argument("--once", action="store_true", help="look once and stop")
    ap.add_argument("--objects", action="store_true", help="also record the objects each session holds (files, tests, "
                                                           "commits, todos) and its process's phase (claude_objects.py)")
    ap.add_argument("--own", help="the sessions ergostat itself started, never recorded again (default: "
                                  f"$ERGOSTAT_STATE_DIR/{OWN}, when it runs as an ergostat daemon)")
    ap.add_argument("--transcripts", help="copy each watched transcript into this folder (unscrubbed: the owner's "
                                          "choice), named on its item as its transcript; 'state': the state folder's "
                                          "sessions/, which the engine reads into claude.* events")
    a = ap.parse_args(argv)
    state_dir = os.environ.get("ERGOSTAT_STATE_DIR")
    own = Path(a.own) if a.own else (Path(state_dir) / OWN if state_dir else None)
    copies = None
    if a.transcripts:
        # 'state': the state folder's sessions/ as a daemon; run by hand, sessions/ beside --state
        base = Path(state_dir) if state_dir else Path(a.state).resolve().parent
        copies = base / "sessions" if a.transcripts == "state" else Path(a.transcripts)
    from .homedir import home
    try:
        h = home()                                  # every model's sessions on this machine (sessionlog.own)
    except RuntimeError:
        h = None
    w = Watch(Path(os.path.expanduser(a.root)), Path(a.state), a.since, a.most, a.idle, a.progress, a.all,
              own=own, transcripts=copies, home=h, objects=a.objects)
    if a.once:
        w.look()
        return 0
    _stop_on_stdin()
    while True:
        w.look()
        time.sleep(a.every)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
