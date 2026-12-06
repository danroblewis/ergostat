"""A scripted stand-in for Claude Code in streaming mode (``claude -p --input-format stream-json --output-format
stream-json``), for the resident tests: never a real model. ``ERGOSTAT_CLAUDE="python3 tests/resident_fake_claude.py"``.

It reads user messages on standard input and answers each as a turn: a ``system/init`` line, an ``assistant`` line
(its usage: the context grows by ``context_step`` tokens a turn), then a ``result`` (``total_cost_usd`` the process's
running total, as Claude Code reports it). It keeps a transcript where Claude Code would. What it says is ruled by the
JSON file ``$FAKE_RULES``:

- ``rules``: by an item's id, else its state: ``{"act": ACTION, "args": {...}, "status": {...}, "ask": "..."}``; an
  action is called through the session's own MCP server (``--mcp-config``), as a real session's tool call is;
  ``{item}`` in a value is the item's id; ``acts``: several actions in one turn (``[{"act", "args"}, ...]``);
  ``by_state``: a rule by the item's state, under its id's rule; ``if_members``: by its members (the ``with (...)``
  lines a resident of many gives): ``none`` (it has none), ``done`` (each is ``resolved``, or ``done_state``) or
  ``some``; ``nth``: a list of rules, the first for the first time this session was given the item in that state,
  the next for the second (the last again after), counted in its transcript;
- ``message``: what it does for each message of the owner's in the turn: ``{"calls": [[TOOL, ARGS], ...], "lines":
  [OBJ, ...]}``, each tool called on its MCP server (its read tools too: ``sees:``) and each line printed, ``{message}``
  in a value (at any depth) the message's id; what the tools said is kept in ``$FAKE_LOG`` as ``tools``;
- ``sleep``: seconds a turn takes; ``fail_resume``: a ``--resume`` ends at once, as one Claude Code cannot find;
- ``by_prompt``: ``{WORDS: RULES}``, the rules of a session whose appended system prompt holds WORDS (several blocks'
  sessions under one ``$FAKE_RULES``: each its role's rules); ``{field.NAME}`` in an action's argument is the item's
  field NAME, as its batch gives it;
- ``note``: what it writes when asked to hand off;
- ``say``: in a rule (or one of its ``acts``), the words it writes just before that call, a text of their own as
  Claude Code writes them (``{item}`` and ``{field.NAME}`` filled in): what the chat's "refers to" reads; ``think``:
  the same, kept as a thinking block before them;
- ``prose``: words it writes before its JSON lines, as a real session's reply has them; ``reply``: what an answer to
  the owner says (none: ``heard: `` and ``heard``).

Each message it took is appended to ``$FAKE_LOG`` (JSON lines: the session, whether resumed, the text); what the
session was started with (its system prompt, its ``--allowedTools``) to ``$FAKE_STARTS``, a line each start."""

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


def keep(kind, content, mid=None):
    rec = {"type": kind, "uuid": str(uuid.uuid4()), "sessionId": SID,
           "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
           "message": {"role": kind, "content": content, **({"model": MODEL} if kind == "assistant" else {}),
                       **({"id": mid} if mid else {})}}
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

    def call(self, name, args, use=None):
        if self.proc is None:
            return "no actions server"
        # as Claude Code calls it: the call's id (its transcript's tool_use id) in _meta
        got = self.ask("tools/call", {"name": name, "arguments": args,
                                      **({"_meta": {"claudecode/toolUseId": use}} if use else {})})
        return ((got.get("result") or {}).get("content") or [{}])[0].get("text") or json.dumps(got)


MCP = Mcp()
CALLS = []                      # this turn's tool calls: (action, its arguments, what it said, its tool_use id, its words, its thinking)
SYSTEM = flag(ARGS, "--append-system-prompt") or ""
for _words, _rules in (RULES.get("by_prompt") or {}).items():
    if _words in SYSTEM:
        RULES = {**RULES, **_rules}
        break
if os.environ.get("FAKE_STARTS"):
    with open(os.environ["FAKE_STARTS"], "a") as f:
        f.write(json.dumps({"session": SID, "system": SYSTEM, "allowed": flag(ARGS, "--allowedTools"),
                            "mcp": bool(flag(ARGS, "--mcp-config"))}) + "\n")
TOKENS = 0 if RESUMED or "predecessor" in SYSTEM else int(RULES.get("context_start", 5000))
COST = 0.0
TURNS = 0


def fill(v, item, fields=None):
    if not isinstance(v, str):
        return v
    v = v.replace("{item}", item)
    return re.sub(r"\{field\.([\w-]+)\}", lambda m: str((fields or {}).get(m.group(1), "")), v)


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
        body = text[m.end():heads[n + 1].start() if n + 1 < len(heads) else len(text)]
        got = re.search(r"^  fields: (.*)$", body, re.M)
        try:
            fields = json.loads(got.group(1)) if got else {}
        except ValueError:
            fields = {}
        rule = (RULES.get("rules") or {}).get(item) or (RULES.get("rules") or {}).get(state)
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
            args = {k: fill(v, item, fields) for k, v in (one.get("args") or {}).items()}
            use = f"toolu_{uuid.uuid4().hex[:12]}"
            got = MCP.call(one["act"], args, use)
            said.append(f"(called {one['act']}: {briefly(got)})")
            CALLS.append((one["act"], args, got, use, fill(one.get("say") or rule.get("say") or "", item, fields),
                          fill(one.get("think") or rule.get("think") or "", item, fields)))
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


for raw in sys.stdin:
    try:
        msg = json.loads(raw)
    except ValueError:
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
    reply = answer(text)
    if TOOLS_SAID and os.environ.get("FAKE_LOG"):
        with open(os.environ["FAKE_LOG"], "a") as f:
            f.write(json.dumps({"session": SID, "tools": TOOLS_SAID, "at": time.time()}) + "\n")
    for name, args, said, use, words, thought in CALLS:
        if thought:                # (its thinking before it, as Claude Code keeps a thinking block)
            keep("assistant", [{"type": "thinking", "thinking": thought}])
        if words:                  # (what it says it is about to do, a text of its own just before the call)
            keep("assistant", [{"type": "text", "text": words}])
        keep("assistant", [{"type": "tool_use", "id": use, "name": f"mcp__actions__{name}", "input": args}])
        keep("user", [{"type": "tool_result", "tool_use_id": use, "content": said}])
    TURNS += 1
    TOKENS += int(RULES.get("context_step", 1000)) + len(text) // 4
    COST += float(RULES.get("cost_step", 0.01))
    usage = {"input_tokens": 3, "cache_read_input_tokens": TOKENS, "cache_creation_input_tokens": 100,
             "output_tokens": 50}
    mid = f"msg_{uuid.uuid4().hex[:16]}"          # (the API message's id: in its transcript line and on the stream)
    keep("assistant", [{"type": "text", "text": reply}], mid)
    out({"type": "assistant", "session_id": SID, "message": {"id": mid, "model": MODEL,
                                                             "content": [{"type": "text", "text": reply}], "usage": usage}})
    out({"type": "result", "subtype": "success", "is_error": False, "result": reply, "session_id": SID,
         "num_turns": 1, "duration_ms": int((time.time() - t0) * 1000), "total_cost_usd": round(COST, 6),
         "usage": usage})
