"""A scripted stand-in for Claude Code in streaming mode (``claude -p --input-format stream-json --output-format
stream-json``), for the resident tests: never a real model. ``ERGOSTAT_CLAUDE="python3 tests/resident_fake_claude.py"``.

It reads user messages on standard input and answers each as a turn: a ``system/init`` line, an ``assistant`` line
(its usage: the context grows by ``context_step`` tokens a turn), then a ``result`` (``total_cost_usd`` the process's
running total, as Claude Code reports it). It keeps a transcript where Claude Code would. What it says is ruled by the
JSON file ``$FAKE_RULES``:

- ``rules``: by an item's id, else its state: ``{"act": ACTION, "args": {...}, "status": {...}, "ask": "..."}``; an
  action is called through the session's own MCP server (``--mcp-config``), as a real session's tool call is;
  ``{item}`` in a value is the item's id (``{key}`` its last part); ``same_as``: another state's rule; ``acts``: several actions in one turn (``[{"act", "args"}, ...]``);
  ``by_state``: a rule by the item's state, under its id's rule; ``if_members``: by its members (the ``with (...)``
  lines a resident of many gives): ``none`` (it has none), ``done`` (each is ``resolved``, or ``done_state``) or
  ``some``; ``nth``: a list of rules, the first for the first time this session was given the item in that state,
  the next for the second (the last again after), counted in its transcript;
- ``message``: what it does for each message of the owner's in the turn: ``{"calls": [[TOOL, ARGS], ...], "lines":
  [OBJ, ...]}``, each tool called on its MCP server (its read tools too: ``sees:``) and each line printed, ``{message}``
  in a value (at any depth) the message's id; what the tools said is kept in ``$FAKE_LOG`` as ``tools``;
- ``sleep``: seconds a turn takes; ``fail_resume``: a ``--resume`` ends at once, as one Claude Code cannot find;
- ``note``: what it writes when asked to hand off;
- ``cost_by``: ``{WORDS: dollars}``: a turn whose message holds WORDS costs that (else ``cost_step``), so one topic's
  turns can cost more than another's; ``usage``: the usage each assistant message reports;
- ``runaway``: ``{"match": WORDS, "messages": N, "every": S, "usage": {...}, "tool": NAME, "ignore_interrupt": BOOL}``:
  a turn whose message holds WORDS (and not "stopped at its cost cap") streams N assistant messages (each twice, its
  first copy with partial output, as Claude Code's stream does), each calling NAME with no result, S seconds apart;
  an ``interrupt`` control request ends it at once with an error result, unless ``ignore_interrupt``;
- ``prose``: words it writes before its JSON lines, as a real session's reply has them; ``reply``: what an answer to
  the owner says (none: ``heard: `` and ``heard``).

Each message it took is appended to ``$FAKE_LOG`` (JSON lines: the session, whether resumed, the text)."""

import json
import os
import re
import subprocess
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path


def flag(args, name):
    return args[args.index(name) + 1] if name in args and args.index(name) + 1 < len(args) else None


ARGS = sys.argv[1:]
RULES = json.loads(Path(os.environ["FAKE_RULES"]).read_text()) if os.environ.get("FAKE_RULES") else {}
SID = flag(ARGS, "--resume") or flag(ARGS, "--session-id") or str(uuid.uuid4())
RESUMED = "--resume" in ARGS
MODEL = flag(ARGS, "--model") or "fake"
BASE = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
TRANSCRIPT = BASE / "projects" / re.sub(r"[^A-Za-z0-9-]", "-", os.path.realpath(os.getcwd())) / f"{SID}.jsonl"

if RESUMED and (RULES.get("fail_resume") or not TRANSCRIPT.exists()):
    print(f"No conversation found with session ID: {SID}", file=sys.stderr)
    sys.exit(1)
TRANSCRIPT.parent.mkdir(parents=True, exist_ok=True)


def out(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def keep(kind, content):
    rec = {"type": kind, "uuid": str(uuid.uuid4()), "sessionId": SID,
           "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
           "message": {"role": kind, "content": content, **({"model": MODEL} if kind == "assistant" else {})}}
    with open(TRANSCRIPT, "a") as f:
        f.write(json.dumps(rec) + "\n")


class Mcp:
    """The session's actions server, started as Claude Code starts it from ``--mcp-config``."""

    def __init__(self):
        self.proc = None
        raw = flag(ARGS, "--mcp-config")
        if not raw:
            return
        conf = json.loads(raw)["mcpServers"]["actions"]
        self.proc = subprocess.Popen([conf["command"], *conf["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     text=True, env={**os.environ, **conf.get("env", {})})
        self.n = 0
        self.ask("initialize", {"protocolVersion": "2025-06-18"})

    def ask(self, method, params):
        self.n += 1
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}) + "\n")
        self.proc.stdin.flush()
        while True:
            d = json.loads(self.proc.stdout.readline())
            if d.get("id") == self.n:
                return d

    def call(self, name, args):
        if self.proc is None:
            return "no actions server"
        got = self.ask("tools/call", {"name": name, "arguments": args})
        return ((got.get("result") or {}).get("content") or [{}])[0].get("text") or json.dumps(got)


MCP = Mcp()
CALLS = []                      # this turn's tool calls: (action, its arguments, what it said)
SYSTEM = flag(ARGS, "--append-system-prompt") or ""
TOKENS = 0 if RESUMED or "predecessor" in SYSTEM else int(RULES.get("context_start", 5000))
COST = 0.0
TURNS = 0


def fill(v, item):
    """``{item}`` the item's id; ``{key}`` the last part of it (``ergostat.goal/queue-short`` → ``queue-short``)."""
    if isinstance(v, str):
        return v.replace("{item}", item).replace("{key}", item.rsplit("/", 1)[-1])
    if isinstance(v, list):
        return [fill(x, item) for x in v]
    return v


def deep(v, mid):
    if isinstance(v, str):
        return v.replace("{message}", mid)
    if isinstance(v, list):
        return [deep(x, mid) for x in v]
    if isinstance(v, dict):
        return {k: deep(x, mid) for k, x in v.items()}
    return v


TOOLS_SAID: list = []


def seen(head: str) -> int:
    """How many of this session's messages (its transcript, across resumes) gave it ``head``: at least 1, this one."""
    n = 0
    for line in TRANSCRIPT.read_text().splitlines() if TRANSCRIPT.exists() else []:
        try:
            d = json.loads(line)
        except ValueError:
            continue
        c = (d.get("message") or {}).get("content")
        if d.get("type") == "user" and isinstance(c, str) and head in c:
            n += 1
    return max(n, 1)


def answer(text):
    """The turn's reply: its tool calls made, its status lines said."""
    if text.startswith("Your context has grown"):
        return RULES.get("note", "I was tracking the integration queue. Nothing waits on anyone.")
    lines, said = [], []
    for m in re.finditer(r"^- (ergostat\.message/\w+) from", text, re.M):
        rule = RULES.get("message")
        if rule:
            for name, args in rule.get("calls") or []:
                TOOLS_SAID.append({"tool": name, "said": MCP.call(name, deep(args, m.group(1)))})
            lines += [json.dumps(deep(o, m.group(1))) for o in rule.get("lines") or []]
            continue
        lines.append(json.dumps({"answer": {"message": m.group(1),
                                            "says": RULES.get("reply") or "heard: " + RULES.get("heard", "ok")}}))
    heads = list(re.finditer(r"^- (\S+/\S+) \[([\w-]+)\]", text, re.M))
    for n, m in enumerate(heads):
        item, state = m.group(1), m.group(2)
        rule = (RULES.get("rules") or {}).get(item) or (RULES.get("rules") or {}).get(state)
        if rule and rule.get("same_as"):             # one rule for several states
            rule = (RULES.get("rules") or {}).get(rule["same_as"])
        if rule and rule.get("by_state"):
            rule = rule["by_state"].get(state)
        if rule and rule.get("nth"):                 # the Nth time this session was given the item in this state
            rule = rule["nth"][min(seen(f"- {item} [{state}]"), len(rule["nth"])) - 1]
        if rule and rule.get("if_members"):
            body = text[m.end():heads[n + 1].start() if n + 1 < len(heads) else len(text)]
            members = re.findall(r"^  with \([\w-]+\): (\S+) \[([\w-]+)\]", body, re.M)
            done = rule.get("done_state", "resolved")
            which = "none" if not members else "done" if all(s == done for _, s in members) else "some"
            rule = rule["if_members"].get(which)
        if not rule:
            lines.append(json.dumps({"status": {"item": item, "is": "declined", "says": "no rule for it"}}))
            continue
        for one in ([rule] if rule.get("act") else []) + list(rule.get("acts") or []):
            args = {k: fill(v, item) for k, v in (one.get("args") or {}).items()}
            got = MCP.call(one["act"], args)
            said.append(f"(called {one['act']}: {briefly(got)})")
            CALLS.append((one["act"], args, got))
        if rule.get("ask"):
            lines.append(json.dumps({"ask": {"item": item, "question": fill(rule["ask"], item)}}))
        if rule.get("status"):
            lines.append(json.dumps({"status": {k: fill(v, item) for k, v in {"item": item, **rule["status"]}.items()}}))
    if RULES.get("prose"):          # (its calls kept in its transcript as a real session's are, not said)
        return "\n".join([RULES["prose"], *lines]) if lines else "nothing to do"
    return "\n".join([*said, *lines]) or "nothing to do"


def briefly(got) -> str:
    """What a tool said, in a few words (never its JSON cut mid-way): its words if it has some, else ok or its error."""
    try:
        v = json.loads(got)
    except (TypeError, ValueError):
        v = got
    if isinstance(v, dict):
        for k in ("error", "says", "said", "summary", "verdict"):
            if isinstance(v.get(k), str) and v[k].strip():
                text = v[k]
                break
        else:
            return "ok"
    else:
        text = str(v)
    text = " ".join(text.split())
    return text if len(text) <= 120 else text[:text.rfind(" ", 0, 119)].rstrip(" ,;:") + "…"


class Lines:
    """Standard input read line by line straight from its descriptor, so a turn can look for an interrupt while it
    streams (``ready``) without a buffer hiding it."""

    def __init__(self):
        self.buf = b""

    def ready(self) -> str | None:
        import select
        while b"\n" not in self.buf and select.select([0], [], [], 0)[0]:
            got = os.read(0, 65536)
            if not got:
                break
            self.buf += got
        return self.take()

    def take(self) -> str | None:
        if b"\n" in self.buf:
            line, self.buf = self.buf.split(b"\n", 1)
            return line.decode()
        return None

    def __iter__(self):
        while True:
            line = self.take()
            if line is None:
                got = os.read(0, 65536)
                if not got:
                    return
                self.buf += got
                continue
            yield line


STDIN = Lines()


def runaway(rule) -> bool:
    """A turn that runs away: assistant messages streamed until an interrupt (unless ignored) or N. True when
    interrupted."""
    global COST
    usage = dict(rule.get("usage") or {"input_tokens": 10, "output_tokens": 2000, "cache_read_input_tokens": 50000})
    for n in range(int(rule.get("messages", 100))):
        mid = f"msg_{uuid.uuid4().hex[:12]}"
        use = f"toolu_{uuid.uuid4().hex[:12]}"
        part = {**usage, "output_tokens": 1}
        for u in (part, usage):                       # (each message's usage twice: its first copy partial)
            out({"type": "assistant", "session_id": SID, "message": {
                "id": mid, "model": MODEL, "usage": u,
                "content": [{"type": "tool_use", "id": use, "name": rule.get("tool", "mcp__actions__resolve"),
                             "input": {}}]}})
        COST += float(rule.get("cost_each", 0.02))
        time.sleep(float(rule.get("every", 0.05)))
        line = STDIN.ready()
        if line and '"interrupt"' in line and not rule.get("ignore_interrupt"):
            return True
    return False


for raw in STDIN:
    try:
        msg = json.loads(raw)
    except ValueError:
        continue
    if msg.get("type") == "control_request":         # (an interrupt between turns: nothing to stop)
        continue
    content = (msg.get("message") or {}).get("content")
    text = content if isinstance(content, str) else json.dumps(content)
    if os.environ.get("FAKE_LOG"):
        with open(os.environ["FAKE_LOG"], "a") as f:
            f.write(json.dumps({"session": SID, "resumed": RESUMED, "text": text, "at": time.time()}) + "\n")
    t0 = time.time()
    out({"type": "system", "subtype": "init", "session_id": SID, "model": MODEL, "tools": []})
    keep("user", text)
    time.sleep(float(RULES.get("sleep", 0)))
    TOOLS_SAID.clear()
    CALLS.clear()
    run_away = RULES.get("runaway")
    if run_away and run_away.get("match", "") in text and "stopped at its cost cap" not in text:
        if os.environ.get("FAKE_LOG"):
            with open(os.environ["FAKE_LOG"], "a") as f:
                f.write(json.dumps({"session": SID, "runaway": True, "at": time.time()}) + "\n")
        if runaway(run_away):
            out({"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "",
                 "session_id": SID, "num_turns": 1, "duration_ms": int((time.time() - t0) * 1000),
                 "total_cost_usd": round(COST, 6)})
            continue
    reply = answer(text)
    if TOOLS_SAID and os.environ.get("FAKE_LOG"):
        with open(os.environ["FAKE_LOG"], "a") as f:
            f.write(json.dumps({"session": SID, "tools": TOOLS_SAID, "at": time.time()}) + "\n")
    for name, args, said in CALLS:
        use = f"toolu_{uuid.uuid4().hex[:12]}"
        keep("assistant", [{"type": "tool_use", "id": use, "name": f"mcp__actions__{name}", "input": args}])
        keep("user", [{"type": "tool_result", "tool_use_id": use, "content": said}])
    TURNS += 1
    TOKENS += int(RULES.get("context_step", 1000)) + len(text) // 4
    COST += next((float(v) for k, v in (RULES.get("cost_by") or {}).items() if k in text),
                 float(RULES.get("cost_step", 0.01)))
    usage = dict(RULES.get("usage") or {"input_tokens": 3, "cache_read_input_tokens": TOKENS,
                                         "cache_creation_input_tokens": 100, "output_tokens": 50})
    keep("assistant", [{"type": "text", "text": reply}])
    out({"type": "assistant", "session_id": SID, "message": {"model": MODEL, "content": [{"type": "text", "text": reply}],
                                                             "usage": usage}})
    out({"type": "result", "subtype": "success", "is_error": False, "result": reply, "session_id": SID,
         "num_turns": 1, "duration_ms": int((time.time() - t0) * 1000), "total_cost_usd": round(COST, 6),
         "usage": usage})
