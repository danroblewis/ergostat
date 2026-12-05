"""Made-up Claude Code transcript lines, as Claude Code writes them (generic words, nothing copied from a real
session): a prompt, a tool call and its result, a turn's end. Used by play.py (sessions played into a folder the
watcher reads) and session.py (a stand-in for Claude Code that runs the hooks)."""

from __future__ import annotations

from datetime import datetime, timezone

CWD = "/home/owner/project"
MODEL = "claude-sonnet-5-5"


def stamp(t: float) -> str:
    return datetime.fromtimestamp(int(t), timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


class Script:
    """One session's lines, each at its second (``at``, relative): ``lines`` is ``[(sec, line), ...]``."""

    def __init__(self, sid: str, t0: float = 0.0, cwd: str = CWD):
        self.sid, self.t0, self.cwd, self.n, self.lines, self.at = sid, t0, cwd, 0, [], 0.0

    def _base(self, kind: str) -> dict:
        return {"type": kind, "timestamp": stamp(self.t0 + self.at), "sessionId": self.sid, "cwd": self.cwd}

    def wait(self, sec: float) -> Script:
        self.at += sec
        return self

    def prompt(self, text: str, gap: float = 4) -> Script:
        self.wait(gap)
        self.lines.append((self.at, {**self._base("user"), "message": {"role": "user", "content": text}}))
        return self

    def say(self, text: str, gap: float = 6, out: int = 300) -> Script:
        """The turn's end: what it says."""
        self.wait(gap)
        self.n += 1
        self.lines.append((self.at, {**self._base("assistant"), "message": {
            "id": f"msg_{self.sid[:4]}_{self.n}", "model": MODEL, "role": "assistant", "stop_reason": "end_turn",
            "content": [{"type": "text", "text": text}],
            "usage": {"input_tokens": 3, "output_tokens": out, "cache_read_input_tokens": 30000,
                      "cache_creation_input_tokens": 800}}}))
        return self

    def use(self, name: str, inp: dict, gap: float = 5) -> str:
        """A tool call (its id returned)."""
        self.wait(gap)
        self.n += 1
        tid = f"toolu_{self.sid[:4]}_{self.n}"
        self.lines.append((self.at, {**self._base("assistant"), "message": {
            "id": f"msg_{self.sid[:4]}_{self.n}", "model": MODEL, "role": "assistant", "stop_reason": "tool_use",
            "content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}],
            "usage": {"input_tokens": 3, "output_tokens": 200, "cache_read_input_tokens": 30000,
                      "cache_creation_input_tokens": 400}}}))
        return tid

    def result(self, tid: str, text: str, error: bool = False, more: dict | None = None, gap: float = 2) -> Script:
        self.wait(gap)
        self.lines.append((self.at, {**self._base("user"), "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tid, "content": text, "is_error": error}]},
            "toolUseResult": f"Error: {text}" if error else (more or {"stdout": text, "stderr": "",
                                                                         "interrupted": False})}))
        return self

    # the tools, each a call and its result
    def read(self, path: str) -> Script:
        return self.result(self.use("Read", {"file_path": f"{self.cwd}/{path}"}), "(the file)")

    def grep(self, pattern: str) -> Script:
        return self.result(self.use("Grep", {"pattern": pattern}), "(matches)")

    def edit(self, path: str) -> Script:
        tid = self.use("Edit", {"file_path": f"{self.cwd}/{path}", "old_string": "a", "new_string": "b"}, gap=12)
        return self.result(tid, f"The file {self.cwd}/{path} has been updated.",
                           more={"filePath": f"{self.cwd}/{path}"})

    def bash(self, cmd: str, out: str, code: int = 0, gap: float = 5, took: float = 8) -> Script:
        tid = self.use("Bash", {"command": cmd}, gap=gap)
        if code:
            return self.result(tid, f"Exit code {code}\n{out}", error=True, gap=took)
        return self.result(tid, out, gap=took)

    def todo(self, subject: str) -> Script:
        tid = self.use("TaskCreate", {"subject": subject, "description": subject}, gap=3)
        self.todos = getattr(self, "todos", 0) + 1
        k = self.todos
        return self.result(tid, f"Task #{k} created successfully: {subject}", gap=1)

    def todo_done(self, k: int) -> Script:
        return self.result(self.use("TaskUpdate", {"taskId": str(k), "status": "completed"}, gap=2),
                           f"Updated task #{k} status", gap=1)
