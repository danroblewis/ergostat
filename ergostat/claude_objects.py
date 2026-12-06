"""The objects a Claude Code session holds, and the process it follows, read from its transcript
(``claude_watch --objects``, ``claude_hook``, ``claude_mine``; examples/claude-code-loop).

Claude Code is a control system ergostat observes and does not rewrite, as a model of Kubernetes is. Its controller is
the model's turn; its sensors the tool results it reads (a test's output, an error); its valves its edits and
commands. Its stocks are the objects it holds open: files edited and not verified, tests failing, todos open, changes
not committed. This module reads one transcript's lines (a session's or a subagent's) and says, as events, what
each tool call and its result did to one of those objects, and which phase of its process the session is in.

**The objects** (each an item; ``{owner}`` is the transcript's own item, ``cc-<sid8>``, put in by the caller):

- ``file/{owner}/<path>``, a file the session holds (its path relative to the session's folder): ``file.read`` (the
  first read, of a file it had not touched), ``file.edited`` (an ``Edit``, ``Write``, ``MultiEdit``,
  ``NotebookEdit`` with no error), ``file.failed`` (a check ran after its last edit and failed), ``file.verified``
  (a check ran after its last edit and passed), ``file.committed`` (a ``git commit`` that exited 0 after its last
  edit), ``file.pushed``, and, when the session ends with it edited and never verified, ``file.abandoned``. An edit
  after a verify moves it back to edited. A Bash command that says plainly what it does to a file (``cat``,
  ``sed -n``, ``grep`` read it; ``sed -i``, ``> f``, a heredoc, ``cp``, ``mv`` edit it; claude_bash.py) moves it
  the same way, with ``tool: Bash`` and ``how`` (the command form); ``rm``/``git rm`` say ``file.removed``, ``mv``
  ``file.moved`` (the source, with ``to``), ``git checkout -- f``/``git restore f`` ``file.restored`` (its edits
  undone). A Bash command's file outside both the session's folder and the folder it ran in (a scratch file in
  /tmp), or its log (``.log``), is an object that owes no check (``held``).
- ``test/{owner}/<sig>``, one test command (its signature: the command without its environment and flags):
  ``test.failed`` or ``test.passed`` each run, with the counts the runner printed and how many runs in a row failed;
  ``test.abandoned`` when the session ends with it failing.
- ``commit/<sha>``: ``commit.made`` (its branch, its subject, how many files), ``commit.pushed``.
- ``todo/{owner}/<n>``: a todo the session wrote (``TaskCreate``/``TaskUpdate``, or the older ``TodoWrite``):
  ``todo.opened``, ``todo.started``, ``todo.done``, ``todo.abandoned`` (open when the session ended).
- ``background/{owner}/<id>``: a command it started in the background: ``background.started``, ``background.ended``
  (Claude Code's task notification: completed, failed or killed).
- ``pr/<number>``: a pull request it opened (``gh pr create`` that printed its address): ``pr.opened``.
- ``process/{owner}``, the session's process: ``process.moved`` when its phase or its stocks change (below), with
  ``phase`` and the stocks; ``process.ended`` when the session ends, with its ``outcome``.

**The phases** (declared here, from the mined process: docs/CLAUDE-CODE-LOOP.md): each tool call has a kind
(``KIND``: explore, plan, edit, verify, commit, delegate, ask, run, other), and the phase is the kind read in
context: ``orient`` (reading, searching, running read-only commands), ``plan`` (writing todos, a plan), ``edit``,
``fix`` (editing, reading or running while a check it ran is failing), ``verify`` (a test or check), ``commit``
(commit, push, open a pull request), ``delegate`` (a subagent asked), ``spinning`` (``SPIN`` calls with no progress:
no edit, no new check outcome, no commit, no todo done; or the same check failing ``SAME`` times in a row), and when
its turn ends, ``done`` (nothing open), ``asking`` (it ended on a question, or asked one) or ``gave-up`` (it stopped
holding files edited and not verified, or a check failing).

What is kept is the structure and short heads: a path, a commit's subject, a test command (its environment dropped),
a todo's subject (100 characters). No output, no file content, no prompt. Nothing here writes outside ergostat or acts
on Claude Code."""

from __future__ import annotations

import hashlib
import os
import re

from . import claude_bash

EDITS = ("Edit", "MultiEdit", "Write", "NotebookEdit")
EXPLORE = {"Read", "Grep", "Glob", "LS", "WebFetch", "WebSearch", "web_search", "fetch_page", "ToolSearch",
           "NotebookRead", "ListAgents", "Skill", "BashOutput", "TaskOutput", "TaskList", "TaskGet"}
PLAN = {"TodoWrite", "TaskCreate", "TaskUpdate", "ExitPlanMode", "EnterPlanMode"}
DELEGATE = {"Agent", "Task", "Workflow", "SendMessage"}
PENDING = 64                     # tool uses kept waiting for their result, per transcript
SUBJECT = 200
SPIN = 25                        # calls with no progress: spinning
SAME = 4                         # the same check failing this many runs in a row: spinning
PHASES = ["orient", "plan", "edit", "fix", "verify", "commit", "delegate", "spinning", "asking", "gave-up", "done"]

TEST = re.compile(r"(?:^|[\s/])(?:pytest|py\.test|tox|nox|jest|vitest|mocha|rspec|phpunit|ctest)(?:\s|$)"
                  r"|(?:^|\s)python3?\s+-m\s+(?:pytest|unittest)\b"
                  r"|(?:^|\s)(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?test\b"
                  r"|(?:^|\s)(?:go|cargo|mix|dotnet|deno|swift|gradle|mvn|bazel)\s+test\b"
                  r"|(?:^|\s)make\s+(?:test|check)\b")
CHECK = re.compile(r"(?:^|[\s/])(?:tsc|mypy|pyright|ruff|eslint|flake8|pylint|shellcheck)(?:\s|$)"
                   r"|(?:^|\s)(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?(?:check|build|lint|typecheck)\b"
                   r"|(?:^|\s)(?:cargo\s+(?:build|check|clippy)|go\s+(?:build|vet))\b"
                   r"|(?:^|\s)python3?\s+-m\s+(?:py_compile|compileall)\b"
                   r"|(?:^|\s)ergostat\s+check\b")
READONLY = re.compile(r"^(?:ls|cat|head|tail|grep|rg|find|wc|pwd|echo|which|tree|jq|du|stat|file|sed\s+-n|awk|sort|"
                      r"uniq|cut|diff|date|env|printenv|test|true|cd|git\s+(?:status|diff|log|show|branch|rev-parse|"
                      r"remote|blame|ls-files|grep)|gh\s+(?:pr|issue|run)\s+(?:view|list|checks|diff))\b")
COMMIT = re.compile(r"(?:^|\s)git(?:\s+-[Cc]\s+\S+)*\s+commit\b")
PUSH = re.compile(r"(?:^|\s)git(?:\s+-[Cc]\s+\S+)*\s+push\b")
PR = re.compile(r"(?:^|\s)gh\s+pr\s+create\b")
PR_URL = re.compile(r"https://\S+/pull/(\d+)")
HEAD_LINE = re.compile(r"^\[([^\]\s]+)(?:\s+\(root-commit\))?\s+([0-9a-f]{7,40})\]\s*(.*)$", re.M)
EXIT = re.compile(r"Exit code (\d+)")
COUNT = {"passed": re.compile(r"(\d+) passed"), "failed": re.compile(r"(\d+) failed"),
         "errors": re.compile(r"(\d+) errors?\b")}
ENV = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=\S*$")
TASK_ID = re.compile(r"#(\d+)")
NOTE = re.compile(r"<task-id>([^<]*)</task-id>.*?<status>([^<]*)</status>", re.S)


def fresh() -> dict:
    """A transcript's labelling state, kept with its place (claude_watch's ``agg["cc"]``; JSON throughout)."""
    return {"pending": {}, "news": [], "cwd": "", "closed": False, "last_mid": None,
            "files": {},                 # path -> read | edited | failing | verified | committed | pushed
            "suites": {},                # sig -> {runs, in_a_row, state, suite}
            "commits": [], "unpushed": [], "todos": {}, "todo_n": 0, "background": {},
            "phase": "", "phase_calls": 0, "calls": 0, "calls_turn": 0, "since_progress": 0, "errors": 0,
            "errors_in_a_row": 0, "turns": 0, "prompts": 0, "edited_turn": False, "phases": [], "fixes": 0,
            "failed_once": False, "sent": {}, "asked": False}


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(c.get("text", "")) for c in content if isinstance(c, dict) and c.get("type") == "text")
    return ""


def _segments(cmd: str) -> list[str]:
    return [s.strip() for s in re.split(r"&&|\|\||;|\n|\|", cmd) if s.strip()]


def _signature(seg: str) -> str:
    words = [w for w in seg.split() if not ENV.match(w) and not w.startswith("-") and not w.isdigit()]
    return " ".join(words)[:160]


def suite_of(cmd: str) -> str | None:
    """The test command a shell line runs, as a signature (its environment assignments and flags dropped), or None."""
    for seg in _segments(cmd):
        if TEST.search(seg):
            return _signature(seg)
    return None


def runner_of(sig: str) -> str:
    """The test runner a test command's signature names (``pytest``, ``npm test``, ``go test``...)."""
    m = TEST.search(sig)
    return " ".join(m.group(0).split()) if m else sig


def check_of(cmd: str) -> str | None:
    """A check that is not a test (a type check, a build, a lint) a shell line runs, as a signature, or None."""
    for seg in _segments(cmd):
        if CHECK.search(seg):
            return _signature(seg)
    return None


def kind_of(name: str, inp: dict, cwd: str = "", root: str | None = None) -> str:
    """A tool call's kind: explore, plan, edit, verify, commit, delegate, ask, run or other. A Bash command that
    plainly changes a file in the session's folder (``root``; its paths resolved against ``cwd``) is an edit."""
    if name in EDITS:
        return "edit"
    if name in EXPLORE:
        return "explore"
    if name in PLAN:
        return "plan"
    if name in DELEGATE:
        return "delegate"
    if name == "AskUserQuestion":
        return "ask"
    if name == "Bash":
        cmd = str(inp.get("command") or "")
        return _bash_kind(cmd, bash_files(cmd, cwd, cwd if root is None else root))
    return "other"


def _bash_kind(cmd: str, ops: list) -> str:
    if suite_of(cmd) or check_of(cmd):
        return "verify"
    if COMMIT.search(cmd) or PUSH.search(cmd) or PR.search(cmd):
        return "commit"
    if any(o[0] != "read" and not o[5] for o in ops):
        return "edit"
    segs = _segments(cmd)
    if segs and all(READONLY.match(s) for s in segs):
        return "explore"
    return "run"


OUTPUTS = (".log", ".out", ".err", ".pid")
WIDE = ("/", "/tmp", "/private/tmp", "/var/tmp", "/Users", "/home")        # a cwd too wide to be a work folder


def bash_files(cmd: str, cwd: str, root: str) -> list[list]:
    """What a Bash command plainly does to files (claude_bash.py), as ``[what, path, how, first, to, loose]``: ``what``
    read, edit, remove or move; ``path`` (and a move's ``to``) named as ``path_of`` names it against the session's
    folder ``root``; ``first`` when it comes before the line's first check, commit or push; ``loose`` when it is not a
    file of the session's work, so no check is owed it: a command's output (a log), or a file outside both the
    session's folder and the folder the command ran in (a scratch file in /tmp; a worktree the command ``cd``-ed into
    is the work)."""
    found = claude_bash.files(cmd, cwd or root)
    cut = next((i for i, seg in enumerate(found.segments) if TEST.search(seg) or CHECK.search(seg)
                or COMMIT.search(" " + seg) or PUSH.search(" " + seg)), len(found.segments))
    out = []
    for what, p, how, seg, to, at in found.ops[:200]:
        rel = path_of(p, root)
        here = at and at not in WIDE and at != os.path.expanduser("~") and p.startswith(at.rstrip("/") + "/")
        loose = (rel.startswith(("/", "~")) and not here) or rel.lower().endswith(OUTPUTS)
        out.append([what, rel, how, seg < cut, path_of(to, root) if to else None, loose])
    return out


def path_of(p: str, cwd: str) -> str:
    p = str(p or "")
    if cwd and (p == cwd or p.startswith(cwd.rstrip("/") + "/")):
        return os.path.relpath(p, cwd)
    home = os.path.expanduser("~")
    return "~" + p[len(home):] if home and p.startswith(home + "/") else p


def _short(text: str, n: int) -> str:
    text = " ".join(str(text or "").split())
    return text[:n] + ("…" if len(text) > n else "")


def _emit(st: dict, event: str, item: str, data: dict) -> None:
    st["news"].append([event, item, {k: v for k, v in data.items() if v not in (None, "")}])
    if "by_use" in st and st.get("use"):         # (asked for: each tool call's own news, by its id; chatnotes.py)
        st["by_use"].setdefault(st["use"], []).append(st["news"][-1])


DOCS = (".md", ".markdown", ".txt", ".rst", ".adoc", ".org")
BINARY = (".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".zip", ".gz", ".tgz", ".tar")


def needs_check(p: str) -> bool:
    """A file whose edit a test or check should follow: anything but prose and binaries (a doc or an image edited is
    not left unverified)."""
    return not p.lower().endswith(DOCS + BINARY)


def held(p: str, st: dict) -> bool:
    """A file the session holds until a check passes: one needing a check that is not loose (a Bash command's file
    outside the session's folder, or its output log: ``bash_files``)."""
    return needs_check(p) and p not in st.get("loose", ())


def _ours(p: str, st: dict) -> bool:
    return p not in st.get("loose", ())


def _file(p: str) -> str:
    return f"file/{{owner}}/{p}"


# --- what is open: the session's stocks --------------------------------------------------------------------------

def stocks(st: dict) -> dict:
    """The session's stocks now: what it holds open."""
    f = [s for p, s in st["files"].items() if held(p, st)] + [
        "verified" for p, s in st["files"].items() if not needs_check(p) and _ours(p, st) and s in ("edited", "failing")]
    return {"files_unverified": sum(1 for s in f if s in ("edited", "failing")),
            "files_uncommitted": sum(1 for s in f if s in ("edited", "failing", "verified", "removed")),
            "tests_failing": sum(1 for s in st["suites"].values() if s["state"] == "failed"),
            "todos_open": sum(1 for s in st["todos"].values() if s["state"] in ("open", "started")),
            "files_changed": sum(1 for s in st["files"].values() if s not in ("read", "restored")),
            "same_failure": max((s["in_a_row"] for s in st["suites"].values() if s["state"] == "failed"), default=0)}


def open_now(st: dict) -> dict:
    """What it holds open, by name: the files edited and not verified, the checks failing, the todos open."""
    return {"unverified": [p for p, s in st["files"].items() if s in ("edited", "failing") and held(p, st)],
            "failing": [s["suite"] for s in st["suites"].values() if s["state"] == "failed"],
            "todos": [t["subject"] for t in st["todos"].values() if t["state"] in ("open", "started")],
            "uncommitted": [p for p, s in st["files"].items() if _ours(p, st) and (
                s in ("verified", "removed") or (s == "edited" and not needs_check(p)))]}


def _move(st: dict, phase: str, why: str = "") -> None:
    """The phase now, and the stocks: ``process.moved`` when either changed."""
    if phase != st["phase"]:
        if st["phase"]:
            st["phases"].append(st["phase"])
            st["phases"] = st["phases"][-200:]
        st["phase"], st["phase_calls"] = phase, 0
        if "trace" in st:                     # the miner's: every phase in order, never cut
            st["trace"].append(phase)
        if phase == "fix":
            st["fixes"] += 1
    s = stocks(st)
    now = {"phase": phase, **s}
    if now != st["sent"]:
        _emit(st, "process.moved", "process/{owner}", {**now, "calls": st["calls"], "calls_turn": st["calls_turn"],
                                                       "fixes": st["fixes"], "why": why or None,
                                                       "session": "{session}"})
        st["sent"] = now


def _phase(kind: str, st: dict) -> str:
    """The phase a call of this kind puts the session in (the declared machine; module docstring)."""
    failing = any(s["state"] == "failed" for s in st["suites"].values()) or any(
        s == "failing" for s in st["files"].values())
    holds = any(s in ("edited", "failing") and held(p, st) for p, s in st["files"].items())
    if (holds and st["since_progress"] >= SPIN) or stocks(st)["same_failure"] >= SAME:
        return "spinning"
    if kind == "commit":
        return "commit"
    if kind == "verify":
        return "verify"
    if kind == "plan":
        return "plan"
    if kind == "delegate":
        return "delegate"
    if kind == "ask":
        return "asking"
    if failing and (kind == "edit" or st["phase"] in ("fix", "verify")):
        return "fix"
    if kind == "edit":
        return "edit"
    if holds and st["phase"] in ("edit", "fix", "spinning"):    # reading or running while it holds edits: still editing
        return st["phase"] if st["phase"] != "spinning" else "edit"
    if kind in ("run", "other") and st["phase"] == "commit":
        return "commit"
    return "orient"


def _progress(st: dict) -> None:
    st["since_progress"] = 0


# --- the transcript's lines --------------------------------------------------------------------------------------

def label(d: dict, st: dict) -> None:
    """One parsed transcript line read for what it says about the session's objects and process (its news kept in
    ``st["news"]``, items named with ``{owner}``, which the caller puts in)."""
    kind = d.get("type")
    st["cwd"] = st["cwd"] or str(d.get("cwd") or "")
    msg = d.get("message") if isinstance(d.get("message"), dict) else {}
    content = msg.get("content")
    if kind == "assistant":
        st["at"] = str(d.get("cwd") or "") or st["cwd"]      # where its Bash commands run (paths resolve against it)
        mid = msg.get("id")
        if mid and mid != st.get("last_mid"):
            st["turns"] += 1
            st["last_mid"] = mid
        for c in content if isinstance(content, list) else []:
            if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("id"):
                st["use"] = str(c["id"])
                _asked(c, st)
        st["use"] = None
        if msg.get("stop_reason") == "end_turn":
            said = _text(content).rstrip()
            turn_ended(st, asked=said.endswith("?"))
        return
    if kind != "user":
        return
    results = [c for c in content if isinstance(c, dict) and c.get("type") == "tool_result"] \
        if isinstance(content, list) else []
    if not results:
        text = _text(content)
        for tid, status in NOTE.findall(text or ""):          # Claude Code's note: a background command ended
            b = st["background"].get(tid.strip())
            if b and b["state"] == "running":
                b["state"] = "ended"
                _emit(st, "background.ended", b["item"], {"status": status.strip()})
        if not d.get("isMeta") and not d.get("isCompactSummary") and text.strip() and not text.lstrip().startswith("<"):
            prompted(st)
        return
    tur = d.get("toolUseResult")
    for r in results:
        use = st["pending"].pop(str(r.get("tool_use_id") or ""), None)
        if use:
            st["use"] = str(r.get("tool_use_id") or "")
            _result(use, r, tur if len(results) == 1 else None, st)
    st["use"] = None


def prompted(st: dict) -> None:
    """The owner (or whoever drives it) said something: a new episode begins."""
    st["prompts"] += 1
    st["calls_turn"], st["edited_turn"], st["asked"] = 0, False, False
    _progress(st)
    _move(st, "orient")


def turn_ended(st: dict, asked: bool = False) -> str:
    """Its turn ended: ``done``, ``asking`` or ``gave-up``, by what it holds open."""
    o = open_now(st)
    if asked or st["asked"]:
        phase, why = "asking", "it ended its turn on a question"
    elif o["unverified"] or o["failing"]:
        phase = "gave-up"
        why = reason(st) or ""
    else:
        phase, why = "done", ""
    _move(st, phase, why)
    return phase


def reason(st: dict, want_commit: bool = False) -> str:
    """What it left open, as a concrete instruction to go on (the Stop hook's reason); empty when nothing is open."""
    o = open_now(st)
    parts = []
    if o["unverified"]:
        n = len(o["unverified"])
        names = ", ".join(o["unverified"][:5]) + (" and more" if n > 5 else "")
        parts.append(f"{n} file{'s' if n != 1 else ''} edited and not verified since ({names}): run the tests or "
                     f"checks that cover {'them' if n != 1 else 'it'}")
    if o["failing"]:
        parts.append("still failing: " + "; ".join(f"`{s}`" for s in o["failing"][:3])
                     + ": fix it and run it again, or say plainly why it cannot pass")
    if o["todos"]:
        parts.append(f"{len(o['todos'])} todo{'s' if len(o['todos']) != 1 else ''} still open ("
                     + "; ".join(o["todos"][:3]) + "): finish them or mark them done")
    if want_commit and o["uncommitted"] and not parts:
        parts.append(f"{len(o['uncommitted'])} verified files not committed: commit them")
    return "; ".join(parts)


def _asked(c: dict, st: dict) -> None:
    name, inp = str(c.get("name") or ""), c.get("input") if isinstance(c.get("input"), dict) else {}
    ops = bash_files(str(inp.get("command") or ""), st.get("at") or st["cwd"], st["cwd"]) if name == "Bash" else []
    k = _bash_kind(str(inp.get("command") or ""), ops) if name == "Bash" else kind_of(name, inp)
    st["calls"] += 1
    st["calls_turn"] += 1
    st["since_progress"] += 1
    keep = {"name": name, "kind": k}
    if name == "Bash":
        keep["command"] = str(inp.get("command") or "")[:4000]
        keep["background"] = bool(inp.get("run_in_background"))
        if ops:
            keep["files"] = ops
    elif name in EDITS or name == "Read":
        keep["path"] = str(inp.get("file_path") or inp.get("notebook_path") or "")
    elif name == "TaskCreate":
        st["todo_n"] += 1
        keep["todo"] = str(st["todo_n"])
        keep["subject"] = _short(inp.get("subject") or inp.get("description") or "", 100)
    elif name == "TaskUpdate":
        keep["todo"] = str(inp.get("taskId") or "")
        keep["status"] = str(inp.get("status") or "")
    elif name == "TodoWrite":
        keep["todos"] = [[_short(t.get("content") or "", 100), str(t.get("status") or "")]
                         for t in inp.get("todos") or [] if isinstance(t, dict)][:50]
    elif name == "AskUserQuestion":
        st["asked"] = True
    _move(st, _phase(k, st))
    st["phase_calls"] += 1                     # this call is the phase's latest
    st["pending"][c["id"]] = keep
    while len(st["pending"]) > PENDING:
        st["pending"].pop(next(iter(st["pending"])))


def _result(use: dict, r: dict, tur, st: dict) -> None:
    name, error = use["name"], bool(r.get("is_error"))
    text = r.get("content") if isinstance(r.get("content"), str) else _text(r.get("content"))
    st["errors"] += 1 if error else 0
    st["errors_in_a_row"] = st["errors_in_a_row"] + 1 if error else 0
    if name == "AskUserQuestion":
        st["asked"] = False
        _progress(st)
        return
    if name == "Read" and not error:
        p = path_of(use.get("path") or "", st["cwd"])
        if p and p not in st["files"]:
            st["files"][p] = "read"
            _emit(st, "file.read", _file(p), {"path": p, "session": "{session}"})
        return
    if name in EDITS:
        if error:
            return
        path = use.get("path") or (tur.get("filePath") if isinstance(tur, dict) else "")
        if not path:
            return
        p = path_of(path, st["cwd"])
        if p in st.get("loose", ()):
            st["loose"].remove(p)
        st["files"][p] = "edited"
        st["edited_turn"] = True
        _progress(st)
        _emit(st, "file.edited", _file(p), {"path": p, "tool": name, "session": "{session}"})
        _move(st, st["phase"])
        return
    if name in ("TaskCreate", "TaskUpdate", "TodoWrite"):
        if not error:
            _todos(use, text or "", tur, st)
            _move(st, st["phase"])
        return
    if name != "Bash":
        return
    if use.get("background"):
        tid = str((tur or {}).get("backgroundTaskId") or "") if isinstance(tur, dict) else ""
        if tid and not error:
            item = f"background/{{owner}}/{tid}"
            st["background"][tid] = {"item": item, "state": "running"}
            _emit(st, "background.started", item, {"command": _signature(_segments(use.get("command") or "x")[0]),
                                                    "session": "{session}"})
        if not error:
            for o in use.get("files") or ():
                _bash_file(o, st)
            _move(st, st["phase"])
        return
    # Bash: its exit is 0 unless the result is an error that says its code; an error saying none (refused, not run,
    # the owner said no) ran nothing
    if isinstance(tur, dict) and tur.get("interrupted"):
        return
    code = 0
    if error:
        m = EXIT.search(text or "")
        if not m:
            return
        code = int(m.group(1))
    cmd = use.get("command") or ""
    out = text if isinstance(text, str) else ""
    if isinstance(tur, dict) and isinstance(tur.get("stdout"), str):
        out = tur["stdout"] + "\n" + str(tur.get("stderr") or "")
    suite, check = suite_of(cmd), check_of(cmd)
    ops = use.get("files") or []
    if code == 0 or suite or check:               # failed: only what came before the check it ran (it ran, so did they)
        for o in ops:
            if o[3]:
                _bash_file(o, st)
    if suite or check:
        _check(suite or check, bool(suite), code, out, st)
    if code == 0 and COMMIT.search(cmd):
        _commit(out, st)
    if code == 0 and PUSH.search(cmd):
        for c in st["unpushed"]:
            _emit(st, "commit.pushed", c, {})
        for p, s in st["files"].items():
            if s == "committed":
                st["files"][p] = "pushed"
                _emit(st, "file.pushed", _file(p), {})
        if st["unpushed"]:
            _progress(st)
        st["unpushed"] = []
    if code == 0 and PR.search(cmd):
        m = PR_URL.search(out or "")
        if m:
            _emit(st, "pr.opened", f"pr/{m.group(1)}", {"number": int(m.group(1)), "session": "{session}"})
            _progress(st)
    if code == 0:
        for o in ops:
            if not o[3]:
                _bash_file(o, st)
    _move(st, st["phase"])


def _bash_file(o: list, st: dict) -> None:
    """One file a Bash command plainly read, edited, removed or moved (``bash_files``)."""
    what, p, how, _, to, loose = o
    if not p:
        return
    data = {"path": p, "tool": "Bash", "how": how, "session": "{session}"}
    if what == "read":
        if p not in st["files"]:
            st["files"][p] = "read"
            _emit(st, "file.read", _file(p), data)
        return
    if what == "restore":                          # its edits undone: nothing to check or commit
        if st["files"].get(p) in ("edited", "failing", "verified", "removed"):
            st["files"][p] = "restored"
            _progress(st)
        _emit(st, "file.restored", _file(p), data)
        return
    lo = st.setdefault("loose", [])
    if loose and p not in lo and st["files"].get(p) in (None, "read"):
        lo.append(p)                              # loose unless the session already holds it
    elif not loose and p in lo:
        lo.remove(p)
    st["files"][p] = "edited" if what == "edit" else "removed"
    if not loose:
        st["edited_turn"] = True
        _progress(st)
    if what == "edit":
        _emit(st, "file.edited", _file(p), data)
    elif what == "remove":
        _emit(st, "file.removed", _file(p), data)
    else:
        _emit(st, "file.moved", _file(p), {**data, "to": to})


def _check(sig: str, is_test: bool, code: int, out: str, st: dict) -> None:
    """A test or a check ran: it verifies (or fails) every file edited since the last check."""
    counts = {k: int(m.group(1)) for k, rx in COUNT.items() for m in [rx.search(out or "")] if m}
    failed = code != 0 or counts.get("failed", 0) > 0 or counts.get("errors", 0) > 0
    key = hashlib.sha1(sig.encode()).hexdigest()[:8]
    s = st["suites"].setdefault(key, {"runs": 0, "in_a_row": 0, "state": "", "suite": sig, "test": is_test})
    before = s["state"]
    s["runs"] += 1
    s["in_a_row"] = s["in_a_row"] + 1 if failed else 0
    s["state"] = "failed" if failed else "passed"
    if before != s["state"]:
        _progress(st)
    if is_test and not failed:              # a pass of the same runner supersedes its earlier failing commands
        r = runner_of(sig)
        for k2, s2 in st["suites"].items():
            if k2 != key and s2["state"] == "failed" and s2.get("test") and runner_of(s2["suite"]) == r:
                s2["state"], s2["in_a_row"] = "passed", 0
                _emit(st, "test.passed", f"test/{{owner}}/{k2}", {"by": sig, "superseded": True})
    if is_test:
        _emit(st, f"test.{s['state']}", f"test/{{owner}}/{key}", {
            "suite": sig, "exit": code, "runs": s["runs"], "failed_in_a_row": s["in_a_row"], "session": "{session}",
            **counts})
    if failed:
        st["failed_once"] = True
    for p, fs in st["files"].items():
        if fs in ("edited", "failing") and held(p, st):
            new = "failing" if failed else "verified"
            if new != fs:
                st["files"][p] = new
                _emit(st, "file.failed" if failed else "file.verified", _file(p), {"by": sig})


def _todos(use: dict, text: str, tur, st: dict) -> None:
    name = use["name"]
    moves = []                                   # (id, subject or None, status)
    if name == "TaskCreate":
        m = TASK_ID.search(text)
        tid = m.group(1) if m else use["todo"]
        if m:
            st["todo_n"] = max(st["todo_n"], int(m.group(1)))
        moves.append((tid, use.get("subject") or "", "pending"))
    elif name == "TaskUpdate":
        moves.append((use.get("todo") or "", None, use.get("status") or ""))
    else:                                        # TodoWrite: the whole list each time, by its position
        for i, (subject, status) in enumerate(use.get("todos") or [], 1):
            moves.append((str(i), subject, status))
    for tid, subject, status in moves:
        if not tid:
            continue
        t = st["todos"].setdefault(tid, {"subject": subject or "", "state": ""})
        if subject:
            t["subject"] = subject
        new = {"pending": "open", "in_progress": "started", "completed": "done", "deleted": "done"}.get(status)
        if not new or new == t["state"]:
            continue
        t["state"] = new
        if new == "done":
            _progress(st)
        _emit(st, f"todo.{'opened' if new == 'open' else new}", f"todo/{{owner}}/{tid}",
              {"subject": t["subject"], "session": "{session}"})


def _commit(out: str, st: dict) -> None:
    m = HEAD_LINE.search(out or "")
    sha = m.group(2) if m else ""
    item = f"commit/{sha[:12]}" if sha else f"commit/{{owner}}-{len(st['commits']) + 1}"
    files = [p for p, s in st["files"].items() if s in ("edited", "failing", "verified", "removed") and _ours(p, st)]
    unverified = [p for p in files if st["files"][p] not in ("verified", "removed")]
    _emit(st, "commit.made", item, {"subject": _short(m.group(3), SUBJECT) if m else None,
                                     "branch": m.group(1) if m else None, "sha": sha or None, "files": len(files),
                                     "unverified": len(unverified), "session": "{session}"})
    for p in files:
        st["files"][p] = "committed"
        _emit(st, "file.committed", _file(p), {"commit": item})
    st["commits"].append(item)
    st["unpushed"].append(item)
    _progress(st)


def ended(st: dict) -> str:
    """The transcript's session ended: what it left open is said once, and its outcome. Returns the outcome."""
    if st["closed"]:
        return ""
    st["closed"] = True
    o = outcome(st)
    for p, s in st["files"].items():
        if s in ("edited", "failing") and held(p, st):
            st["files"][p] = "abandoned"
            _emit(st, "file.abandoned", _file(p), {"was": s})
    for key, s in st["suites"].items():
        if s["state"] == "failed" and s.get("test", True):
            _emit(st, "test.abandoned", f"test/{{owner}}/{key}", {})
    for tid, t in st["todos"].items():
        if t["state"] in ("open", "started"):
            t["state"] = "abandoned"
            _emit(st, "todo.abandoned", f"todo/{{owner}}/{tid}", {})
    _emit(st, "process.ended", "process/{owner}", {"outcome": o, "phases": compress(st["phases"] + [st["phase"]]),
                                                    "calls": st["calls"], "fixes": st["fixes"],
                                                    "commits": len(st["commits"]), "session": "{session}"})
    return o


def outcome(st: dict) -> str:
    """How a session (or an episode) ended, by what it left: ``committed`` (verified and committed, nothing open),
    ``verified`` (verified, not committed), ``unverified`` (files edited and never verified), ``failing`` (a check it
    ran still failing), ``no-edits`` (it changed no file)."""
    o = open_now(st)
    if o["failing"]:
        return "failing"
    if o["unverified"]:
        return "unverified"
    if all(s in ("read", "restored") or not _ours(p, st) for p, s in st["files"].items()):
        return "no-edits"
    if o["uncommitted"]:
        return "verified"
    return "committed"


def compress(phases: list[str]) -> list[str]:
    """Runs of one phase said once: ``orient edit edit verify`` → ``orient edit verify``."""
    out = []
    for p in phases:
        if p and (not out or out[-1] != p):
            out.append(p)
    return out[-60:]


def label_file(path, st: dict | None = None) -> dict:
    """A whole transcript labelled (the hook and the miner read one at a time)."""
    import json
    st = st or fresh()
    with open(path, "rb") as f:
        for raw in f:
            if b'"type"' not in raw[:200] and b'"type"' not in raw:
                continue
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            if isinstance(d, dict):
                label(d, st)
    return st
