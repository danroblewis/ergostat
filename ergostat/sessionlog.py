"""Every AI session's conversation, kept (SPEC §12h, §5a): a ``claude -p`` that ergostat starts (an ``ai`` block's own,
or one of the modelling tiers' calls: the AI tier, the drafter, the reviewer, the redesigner) is given a session id
chosen here (``--session-id``), and its run records it as an item of the built-in materialization ``session`` (or the one
the model declares for ``session/*``), with no YAML: ``session.started`` (caused by the run, its role, model, session
id and ``transcript``), then ``session.ran`` or ``session.failed`` (its cost, turns, time, what it said last).

While it runs, the complete lines Claude Code writes to its own file (``~/.claude/projects/<cwd>/<id>.jsonl``, or
under ``$CLAUDE_CONFIG_DIR``) are copied, every credential the session was given scrubbed (``[token]``), into
``sessions/<item>.jsonl`` in the state directory, at most ``CAP`` bytes (then one line says the rest was cut). The
item names that copy as its ``transcript`` (format ``claude-session``), so the engine's transcript reader
(``transcripts.py``) records each line as a ``claude.*`` event about the session as it grows, and the session's end
event makes it read the last of it. The run's end names its sessions (``ai.items``), so the run's object links them.
As dev/bin/sessions.py does for the factory's own sessions."""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path

CAP = 20 * 1024 * 1024 - 4096      # bytes of one kept transcript (the page serves a file up to 20 MB)
SECRETS = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")   # what a session is given to sign in
EVERY = 2.0                        # seconds between copies while it runs


def secrets(env: dict | None) -> list[str]:
    """The credentials in a session's environment, which no kept line may hold."""
    env = os.environ if env is None else env
    return [v for k in SECRETS if len(v := str(env.get(k) or "")) >= 8]


def scrub(text: str, secret: list[str]) -> str:
    for s in secret:
        text = text.replace(s, "[token]")
    return text


class Copy:
    """Claude Code's file, copied as it grows: whole lines only, the secrets scrubbed, at most ``cap`` bytes."""

    def __init__(self, src: Path, dest: Path, secret: list[str], cap: int = CAP, keep: bool = False):
        """``keep``: a session resumed (a resident's, after its wrapper started again): its copy is added to from where
        its file is now, never written afresh."""
        self.src, self.dest, self.secret, self.cap = src, dest, secret, cap
        self.offset = self.size = self.lines = 0
        self.cut = False
        self.lock = threading.Lock()
        dest.parent.mkdir(parents=True, exist_ok=True)
        if keep and dest.exists():
            self.size = dest.stat().st_size
            try:
                self.offset = src.stat().st_size
            except OSError:
                self.offset = 0
        else:
            dest.write_bytes(b"")

    def step(self) -> int:
        """The new complete lines copied; how many."""
        with self.lock:
            try:
                with open(self.src, "rb") as fh:
                    fh.seek(self.offset)
                    chunk = fh.read()
            except OSError:
                return 0
            end = chunk.rfind(b"\n")
            if end < 0:
                return 0
            self.offset += end + 1
            n = 0
            with open(self.dest, "ab") as out:
                for raw in chunk[:end].split(b"\n"):
                    text = scrub(raw.decode(errors="replace"), self.secret).strip()
                    if not text or self.cut:
                        continue
                    data = (text + "\n").encode()
                    if self.size + len(data) > self.cap:
                        self.cut = True
                        data = (json.dumps({"type": "system", "subtype": "truncated",
                                            "note": f"the transcript passed {self.cap} bytes: the rest was not kept"})
                                + "\n").encode()
                    out.write(data)
                    self.size += len(data)
                    self.lines += 1
                    n += 1
            return n

    def follow(self, every: float = EVERY):
        """A thread copying every ``every`` seconds until the returned stop is called (which copies the last)."""
        done = threading.Event()

        def loop():
            while not done.wait(every):
                self.step()
        t = threading.Thread(target=loop, daemon=True, name="session-copy")
        t.start()

        def stop():
            done.set()
            t.join(30)
            self.step()
        return stop


BUSY = 3600.0                      # a copy written to within this long may be a session still going: never pruned


def prune(state_dir, age: float, most: float, now: float | None = None) -> list[str]:
    """The kept copies in ``<state>/sessions/`` (ergostat's own ``*.jsonl``, one directory listing: never the record)
    older than ``age`` seconds removed, then the oldest until they hold at most ``most`` bytes; none written to within
    ``BUSY``. Their conversations stay in the record as ``claude.*`` events. Returns the names removed."""
    now = time.time() if now is None else now
    d = Path(state_dir) / "sessions"
    try:
        found = [(e.stat().st_mtime, e.stat().st_size, e.name) for e in os.scandir(d)
                 if e.name.endswith(".jsonl") and e.is_file(follow_symlinks=False)]
    except OSError:
        return []
    gone: list[str] = []
    total = sum(s for _, s, _ in found)
    for mtime, size, name in sorted(found):
        if now - mtime < BUSY or (now - mtime <= age and total <= most):
            continue
        try:
            os.unlink(d / name)
        except OSError:
            continue
        total -= size
        gone.append(name)
    return gone


def tag_of(run: str | None) -> str:
    return (run or f"{time.time_ns():x}")[:8]


OWN = "claude-sessions.jsonl"      # the sessions ergostat started: their ids, so Claude Code's watcher never records them again


def own(state_dir, sid: str, item: str) -> None:
    """A session ergostat starts, named before it starts (``OWN`` in the state folder, a line ``{"sid", "item"}``):
    ``ergostat.claude_watch`` run as this project's daemon reads it, records nothing for that session again and names
    its item as its subagents' ``parent`` (docs/proposals/claude-code-watch.md section 3). Also in ``$ERGOSTAT_HOME``:
    a watcher in any other model on this machine records nothing of it either."""
    from .homedir import home
    line = json.dumps({"sid": sid, "item": item, "state": str(state_dir)}) + "\n"
    try:
        dirs = [Path(state_dir), home()]
    except RuntimeError:
        dirs = [Path(state_dir)]
    for d in dirs:
        try:
            with open(d / OWN, "a") as f:
                f.write(line)
        except OSError:
            pass


class Kept:
    """One ``claude -p`` session a run starts, kept as an item: ``started`` before it starts, ``ended`` after."""

    def __init__(self, p, item: str, role: str, *, model: str | None = None, run: str | None = None,
                 block: str | None = None, cwd: str | None = None, env: dict | None = None, sid: str | None = None,
                 keep: bool = False):
        from .session import display_path, transcript_of
        self.p, self.item, self.role, self.model, self.run, self.block = p, item, role, model, run, block
        self.sid = sid or str(uuid.uuid4())
        self.cwd = cwd or os.getcwd()
        self.src = transcript_of(self.sid, self.cwd, env=env)
        self.dest = p.dir / "sessions" / f"{item.split('/', 1)[-1]}.jsonl"
        self.copy = Copy(self.src, self.dest, secrets(env), keep=keep)
        self.shown = "file:" + display_path(self.dest, p)
        self.began = time.time()
        self._stop = None
        if not keep:
            own(p.dir, self.sid, item)

    def flags(self) -> list[str]:
        return ["--session-id", self.sid]

    def add(self, type: str, data: dict) -> None:
        self.p.events.add(type, item=self.item, source=self.block or self.role, causedby=self.run, data=data)

    def started(self, **more) -> "Kept":
        self.add("session.started", {"role": self.role, "model": self.model, "started": self.began, "session_id": self.sid,
                                     "transcript": self.shown, "run": self.run, "block": self.block, "workdir": self.cwd,
                                     **more})
        self._stop = self.copy.follow()
        return self

    def ended(self, result: dict | None = None, error: str | None = None, ai: dict | None = None) -> None:
        """Its end: the last of its file copied, then ``session.ran`` (or ``.failed``: an error, or no result)."""
        if self._stop is not None:
            self._stop()
            self._stop = None
        else:
            self.copy.step()
        r = result if isinstance(result, dict) else {}
        cost = (ai or {}).get("cost_usd") if ai else r.get("total_cost_usd")
        bad = bool(error) or not r or bool(r.get("is_error"))
        said = error or str(r.get("result") or "")
        rec = {"model": self.model, "turns": int(r.get("num_turns") or (ai or {}).get("turns") or 0),
               "seconds": round(float(r["duration_ms"]) / 1000, 1) if isinstance(r.get("duration_ms"), (int, float))
               else round(time.time() - self.began, 1),
               **({"cost_usd": round(float(cost), 6)} if isinstance(cost, (int, float)) else {}),
               **({"ai": ai} if ai else {}), "lines": self.copy.lines, "truncated": self.copy.cut,
               "error": bad, "said": scrub(said, self.copy.secret)[-1500:]}
        self.add("session.failed" if bad else "session.ran", rec)


def result_of(text: str) -> dict | None:
    """Claude Code's result message in what ``claude -p --output-format json`` (or ``stream-json``) printed."""
    for line in reversed((text or "").strip().splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if isinstance(d, dict) and (d.get("type") == "result" or "total_cost_usd" in d):
            return d
    try:
        d = json.loads(text)
        return d if isinstance(d, dict) else None
    except ValueError:
        return None


RUNS_LOOKED = 5                    # an agent's latest runs looked through for its latest session


def sessions_of(events, id: str) -> list[str]:
    """The AI sessions whose conversation a page shows for ``id``: a session itself; a run's object
    (``ergostat.run/BLOCK/RUN``), the sessions its run started; an agent (``ergostat.agent/NAME``, or its name), the
    sessions of its latest run that started any (of its last ``RUNS_LOOKED``). Read by the run's id and the agent's
    item (indexed), never by reading the record through."""
    from .spec.ir import SESSION
    from .spec.runitems import run_of
    if not isinstance(id, str) or not id:
        return []
    if id.startswith(SESSION + "/"):
        return [id]
    got = run_of(id)
    if got is not None:
        runs = [got[1]]
    else:
        name = id.split("/", 1)[1] if id.startswith("ergostat.agent/") else id
        runs = [e["id"] for e in reversed(events.query(n=RUNS_LOOKED, item=name, type="agent.started"))]
    for run in runs:
        found = list(dict.fromkeys(e["item"] for e in events.caused_by(run)
                                   if e.get("type") == "session.started" and isinstance(e.get("item"), str)))
        if found:
            return found
    return []


def conversation(events, id: str, n: int) -> list[dict]:
    """The newest ``n`` lines (``claude.*`` events) of ``id``'s sessions (``sessions_of``), oldest first."""
    evs = [e for s in sessions_of(events, id) for e in events.query(n=n, item=s, type="claude.*")]
    return sorted(evs, key=lambda e: e.get("seq") or 0)[-n:]
