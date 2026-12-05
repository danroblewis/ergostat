"""Claude Code's hooks as the sensors and valves of its own loop (examples/claude-code-loop; docs/CLAUDE-CODE-LOOP.md).

Claude Code runs a command at each hook (its settings' ``hooks:``), with what happened as JSON on standard input,
and reads its answer (https://code.claude.com/docs/en/hooks). This is that command:

``python3 -m ergostat.claude_hook pre|post|stop|end --config .claude/ergostat-loop.json``

Each call reads the session's transcript on from where the last call left off (its place and the labelling, from
``claude_objects``, kept in the config's ``state`` folder, one file per session), so it knows the objects the session
holds and the phase of its process. Then:

- **pre** (``PreToolUse``): refuses the call when it would pass a limit (``limits`` in the config, written from the
  model's goals by the example's ``sim/install_hooks.py``): ``calls_turn``, the tool calls since the owner's last
  prompt; ``phase: {PHASE: N}``, the calls in one phase in a row (``orient: 60`` stops a session reading for ever; ``fix:
  40`` one that edits and tests round and round). The refusal tells the model why, in the words of the process: what
  phase it is in, what it holds open, what to do instead (``permissionDecision: deny``, which Claude Code gives the
  model as the tool's result). A refused call is the event ``process.refused``.
- **post** (``PostToolUse``): reads on only (what the call did is in the transcript), so the events go out as they
  happen.
- **stop** (``Stop``): when the session would stop holding files edited and not verified, a check failing, or todos
  open, it is told to go on (``decision: block``) with the concrete reason (``claude_objects.reason``: "2 files edited
  and not verified since (src/a.py, src/b.py): run the tests or checks that cover them"), at most ``reengage.most``
  times in one episode (Claude Code's own cap is 8 in a row); then it is let stop, and that is ``gave-up``. A
  re-engagement is the event ``process.reengaged``.
- **end** (``SessionEnd``): the session ended: the files it left edited and never verified are ``file.abandoned``, its
  failing tests ``test.abandoned``, its open todos ``todo.abandoned``, and ``process.ended`` says its outcome.

What each call learned is appended to the config's ``events`` file as event lines (``{"event", "item", "data"}``,
the items named ``cc-<sid8>`` as the watcher names them); ``python3 -m ergostat.claude_hook relay --events FILE``,
a program block's daemon in the model, prints them for ergostat to record. Nothing is sent over the network, and a
hook that fails says nothing (Claude Code goes on as if there were no hook): it never stands in the session's way
by accident. It reads Claude Code's transcript and writes only its own state and events files."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from . import claude_objects as co


def _load(path: Path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def _owner(sid: str) -> str:
    return f"cc-{sid[:8]}"


class Session:
    """One session's labelling, read on from its transcript's last place."""

    def __init__(self, state_dir: Path, sid: str):
        self.path = state_dir / f"{sid}.json"
        self.sid = sid
        got = _load(self.path, None)
        self.s = got if isinstance(got, dict) and "cc" in got else {"cc": co.fresh(), "off": 0, "turn": 0,
                                                                    "calls_turn": 0, "reengaged": 0, "refused": 0}

    @property
    def cc(self) -> dict:
        return self.s["cc"]

    def read(self, transcript: str) -> None:
        try:
            with open(transcript, "rb") as f:
                f.seek(self.s["off"])
                data = f.read()
        except OSError:
            return
        end = data.rfind(b"\n")
        if end < 0:
            return
        for raw in data[:end].split(b"\n"):
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            if isinstance(d, dict):
                co.label(d, self.cc)
        self.s["off"] += end + 1
        if self.cc["prompts"] != self.s["turn"]:              # the owner said something: a new episode
            self.s.update(turn=self.cc["prompts"], calls_turn=0, reengaged=0)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.s))
        os.replace(tmp, self.path)

    def news(self, events: Path, extra: list | None = None) -> None:
        owner = _owner(self.sid)
        item = f"session/{owner}"
        lines = []
        for event, it, data in self.cc["news"] + (extra or []):
            data = {k: (item if v == "{session}" else v) for k, v in data.items()}
            lines.append(json.dumps({"event": event, "item": it.replace("{owner}", owner), "data": data}))
        self.cc["news"] = []
        if lines:
            events.parent.mkdir(parents=True, exist_ok=True)
            with open(events, "a") as f:
                f.write("\n".join(lines) + "\n")


def pre(h: dict, cfg: dict, sess: Session) -> dict | None:
    """The call about to be made, against the limits: None (no word) or Claude Code's refusal."""
    lim = cfg.get("limits") or {}
    name = str(h.get("tool_name") or "")
    inp = h.get("tool_input") if isinstance(h.get("tool_input"), dict) else {}
    kind = co.kind_of(name, inp)
    st = sess.cc
    if str(h.get("tool_use_id") or "") in st["pending"]:  # the transcript already has this call: counted
        nxt, in_phase = st["phase"], st["phase_calls"]
    else:
        nxt = co._phase(kind, st)
        in_phase = (st["phase_calls"] + 1) if nxt == st["phase"] else 1
    calls = sess.s["calls_turn"] + 1
    why = None
    most = lim.get("calls_turn")
    if most and calls > int(most):
        why = (f"This would be tool call {calls} since the owner's last message; the limit is {most} ("
               f"`calls-per-turn` in the model's parameters).")
    pm = (lim.get("phase") or {}).get(nxt)
    if why is None and pm is not None and in_phase > int(pm):
        why = f"This would be call {in_phase} in a row in the {nxt} phase; the limit is {pm} (`{nxt}-calls` in the model's parameters)."
    if why is None:
        sess.s["calls_turn"] = calls
        return None
    left = co.reason(st)
    advice = {"orient": "Stop exploring: say what you found and start the change, or ask the owner.",
              "fix": "Stop the edit-and-test loop: say what fails and why, and what you would try next.",
              "spinning": "You are making no progress: say plainly what is stuck.",
              "verify": "Stop re-running checks: read the failure and fix it, or say why it cannot pass."}.get(
        nxt, "Wrap up: say where you are and what is left.")
    text = f"{why} {advice}" + (f" Still open: {left}." if left else "")
    sess.s["refused"] += 1
    sess.news(Path(cfg["events"]), [["process.refused", "process/{owner}", {
        "tool": name, "kind": kind, "phase": nxt, "calls_turn": calls, "in_phase": in_phase, "why": why,
        "refused": sess.s["refused"], "session": "{session}"}]])
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": text}}


def stop(h: dict, cfg: dict, sess: Session) -> dict | None:
    """The session would stop: let it, or send it back with what it left open."""
    re_cfg = cfg.get("reengage") or {}
    most = int(re_cfg.get("most", 2))
    why = co.reason(sess.cc, want_commit=bool(re_cfg.get("commit")))
    if not why or not most or sess.s["reengaged"] >= most:
        co.turn_ended(sess.cc, asked=str(h.get("last_assistant_message") or "").rstrip().endswith("?"))
        return None
    if str(h.get("last_assistant_message") or "").rstrip().endswith("?"):
        co.turn_ended(sess.cc, asked=True)               # it asked the owner something: theirs to answer
        return None
    sess.s["reengaged"] += 1
    o = co.open_now(sess.cc)
    sess.news(Path(cfg["events"]), [["process.reengaged", "process/{owner}", {
        "why": why, "time": sess.s["reengaged"], "of": most, "unverified": len(o["unverified"]),
        "failing": len(o["failing"]), "todos": len(o["todos"]), "session": "{session}"}]])
    return {"decision": "block",
            "reason": f"Not done yet: {why}. (ergostat's loop, re-engagement {sess.s['reengaged']} of {most}; "
                      f"if it truly cannot be done, say so plainly and why.)"}


def hook(which: str, cfg_path: Path, stdin) -> int:
    try:
        h = json.load(stdin)
        cfg = _load(cfg_path, {})
        base = cfg_path.parent
        cfg["events"] = str(base / cfg.get("events", "ergostat-events.jsonl"))
        sid = str(h.get("session_id") or "unknown")
        sess = Session(base / cfg.get("state", "ergostat-loop"), sid)
        sess.read(str(h.get("transcript_path") or ""))
        out = pre(h, cfg, sess) if which == "pre" else stop(h, cfg, sess) if which == "stop" else None
        if which == "end":                               # SessionEnd: what it left open, said once, and its outcome
            co.ended(sess.cc)
        sess.news(Path(cfg["events"]))
        sess.save()
    except Exception as e:                               # never in the session's way by accident
        print(f"ergostat hook: {e}", file=sys.stderr)
        return 0
    if out:
        print(json.dumps(out))
    return 0


def relay(events: Path, place: Path, every: float, once: bool) -> int:
    """The hooks' events file, printed on as event lines for ergostat to record (a program block's daemon)."""
    off = int(_load(place, {}).get("off", 0))
    while True:
        try:
            with open(events, "rb") as f:
                f.seek(off)
                data = f.read()
        except OSError:
            data = b""
        end = data.rfind(b"\n")
        if end >= 0:
            for raw in data[:end].split(b"\n"):
                if raw.strip():
                    print(raw.decode("utf-8", "replace"), flush=True)
            off += end + 1
            place.parent.mkdir(parents=True, exist_ok=True)
            place.write_text(json.dumps({"off": off}))
        if once:
            return 0
        time.sleep(every)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m ergostat.claude_hook", description=__doc__.split("\n\n")[0])
    ap.add_argument("which", choices=["pre", "post", "stop", "end", "relay"])
    ap.add_argument("--config", default=".claude/ergostat-loop.json", help="the hooks' config (limits, re-engagement)")
    ap.add_argument("--events", help="relay: the hooks' events file")
    ap.add_argument("--place", help="relay: where it keeps its place (default: beside the events file)")
    ap.add_argument("--every", type=float, default=2.0, help="relay: seconds between looks (2)")
    ap.add_argument("--once", action="store_true", help="relay: look once and stop")
    a = ap.parse_args(argv)
    if a.which == "relay":
        ev = Path(a.events or ".claude/ergostat-events.jsonl")
        return relay(ev, Path(a.place) if a.place else ev.with_suffix(".place.json"), a.every, a.once)
    cfg = Path(a.config)
    if not cfg.is_absolute():
        cfg = Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".") / cfg
    return hook(a.which, cfg, sys.stdin)


if __name__ == "__main__":
    sys.exit(main())
