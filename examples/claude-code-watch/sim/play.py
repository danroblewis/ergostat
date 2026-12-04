#!/usr/bin/env python3
"""Plays a Claude Code project folder as if its sessions were running: ``play.py [--into DIR] [--speed X] [--all]``.

It writes, a few lines at a time, what Claude Code writes for a session that spawns subagents and runs a workflow,
into ``sim/state/projects/demo/`` (made up, generic words, nothing copied from a real session):

- the session ``5e551011-...``, asked to review a proposal; it spawns three reviewers (depth 1); the second spawns
  one more (depth 2, its ``parentAgentId`` the reviewer's) to check the numbers; the third never finishes (it is
  still running when the play ends, then goes quiet);
- a workflow, ``wf_b1d0e5a7-001`` (*build-pipeline*): two phases, three agents; as Claude Code does, its journal
  (``workflows/wf_*.json``) is written only when it ends, ``completed``: until then only its agents' files say it runs.

The third reviewer's meta names its model ``inherit`` (as Claude Code's does when a subagent takes its parent's): its
transcript names the real one.

Each assistant message carries its usage, so the watcher prices it. Its place is kept in ``sim/state/play.json``;
``--all`` writes everything at once (the tests)."""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SID = "5e551011-7a1e-4c0d-9b5e-000000000001"
T0 = datetime(2026, 12, 4, 10, tzinfo=timezone.utc).timestamp()   # the play's second 0 (main sets it from the clock)
WF = "wf_b1d0e5a7-001"


def ts(sec: float) -> str:
    return datetime.fromtimestamp(T0 + int(sec), timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def user(sec, text, agent=None):
    return {"type": "user", "timestamp": ts(sec), "sessionId": SID, "cwd": "/home/owner/project", "isSidechain": bool(agent),
            **({"agentId": agent} if agent else {}), "message": {"role": "user", "content": text}}


def said(sec, n, text, model="claude-sonnet-5-5", agent=None, out=400, read=20000, stop="end_turn"):
    return {"type": "assistant", "timestamp": ts(sec), "sessionId": SID, **({"agentId": agent} if agent else {}),
            "message": {"id": f"msg_{agent or 'main'}_{n}", "model": model, "role": "assistant", "stop_reason": stop,
                        "content": [{"type": "text", "text": text}],
                        "usage": {"input_tokens": 3, "output_tokens": out, "cache_read_input_tokens": read,
                                  "cache_creation_input_tokens": 1500}}}


def other(sec, agent=None):   # a line the watcher skips (an API request record)
    return {"type": "api-request", "timestamp": ts(sec), "sessionId": SID, **({"agentId": agent} if agent else {})}


SUB = f"{SID}/subagents"
REVIEWERS = [("a1111111111111111", "Review the proposal's words", "claude-sonnet-5-5", 30, 150),
             ("a2222222222222222", "Review the proposal's costs", "claude-sonnet-5-5", 35, 210),
             ("a3333333333333333", "Review the proposal's tests", "claude-haiku-5-5", 40, None)]
CHECKER = ("a4444444444444444", "Check the numbers in the cost table", "claude-haiku-5-5", 90, 160)
WORKFLOW_AGENTS = [("a5555555555555555", "plan", "Wave A: plan", 240, 300),
                   ("a6666666666666666", "build-parser", "Wave B: build", 310, 420),
                   ("a7777777777777777", "build-page", "Wave B: build", 310, 450)]


def timeline() -> list[tuple[float, str, object]]:
    """(second, file, line or whole JSON file) in order."""
    t: list = [(0, f"{SID}.jsonl", {"type": "ai-title", "aiTitle": "Review the proposal and build it", "sessionId": SID}),
               (1, f"{SID}.jsonl", user(1, "Review the proposal in docs/proposal.md with three reviewers, then build it.")),
               (5, f"{SID}.jsonl", said(5, 1, "I will ask three reviewers, one for its words, costs and tests.", out=300)),
               (25, f"{SID}.jsonl", other(25))]
    for aid, desc, model, start, end in REVIEWERS:
        t.append((start, f"{SUB}/agent-{aid}.meta.json",
                  {"agentType": "general-purpose", "description": desc, "model": "inherit" if end is None else model,
                   "spawnDepth": 1,
                   "toolUseId": f"toolu_{aid}", "finished": False}))
        t.append((start, f"{SUB}/agent-{aid}.jsonl", user(start, f"{desc}: read docs/proposal.md and say what is wrong.\n"
                                                                 "Return a short list.", agent=aid)))
        for k in range(1, 4):
            t.append((start + 15 * k, f"{SUB}/agent-{aid}.jsonl",
                      said(start + 15 * k, k, f"Reading part {k}.", model=model, agent=aid, stop="tool_use")))
        if end:
            t.append((end, f"{SUB}/agent-{aid}.jsonl",
                      said(end, 9, f"{desc}: two findings, both small.", model=model, agent=aid, out=900)))
            t.append((end, f"{SUB}/agent-{aid}.meta.json",
                      {"agentType": "general-purpose", "description": desc, "model": model, "spawnDepth": 1,
                       "toolUseId": f"toolu_{aid}", "finished": True}))
    aid, desc, model, start, end = CHECKER
    meta = {"agentType": "general-purpose", "description": desc, "model": model, "spawnDepth": 2,
            "parentAgentId": REVIEWERS[1][0], "toolUseId": f"toolu_{aid}"}
    t += [(start, f"{SUB}/agent-{aid}.meta.json", {**meta, "finished": False}),
          (start, f"{SUB}/agent-{aid}.jsonl", user(start, "Check each number in the cost table against the prices.",
                                                    agent=aid)),
          (start + 30, f"{SUB}/agent-{aid}.jsonl", said(start + 30, 1, "Checking.", model=model, agent=aid)),
          (end, f"{SUB}/agent-{aid}.jsonl", said(end, 2, "One number is off by ten: the cache price.", model=model,
                                                 agent=aid)),
          (end, f"{SUB}/agent-{aid}.meta.json", {**meta, "finished": True})]
    t.append((220, f"{SID}.jsonl", said(220, 2, "The reviewers found five small things; I fixed them. Now the build "
                                                "workflow.", out=600, read=60000)))
    journal = {"runId": WF, "workflowName": "build-pipeline", "summary": "Plan, then build the parser and the page",
               "startTime": 0, "phases": [{"title": "Wave A: plan"}, {"title": "Wave B: build"}], "status": "running",
               "workflowProgress": []}
    for n, (aid, label, phase, start, end) in enumerate(WORKFLOW_AGENTS, 1):
        entry = {"type": "workflow_agent", "index": n, "label": label, "phaseTitle": phase, "agentId": aid,
                 "model": "claude-sonnet-5-5", "state": "running"}
        journal = {**journal, "workflowProgress": [*journal["workflowProgress"], entry]}
        wsub = f"{SUB}/workflows/{WF}"
        wmeta = {"agentType": "workflow-subagent", "description": label, "workflowPhase": phase, "spawnDepth": 1,
                 "model": "claude-sonnet-5-5", "inWorkflowRun": True}
        t += [(start, f"{wsub}/agent-{aid}.meta.json", wmeta),
              (start, f"{wsub}/agent-{aid}.jsonl", user(start, f"You are one builder in a workflow: {label}.", agent=aid)),
              (start + 20, f"{wsub}/agent-{aid}.jsonl", said(start + 20, 1, "Working.", agent=aid, stop="tool_use")),
              (end, f"{wsub}/agent-{aid}.jsonl", said(end, 2, f"{label}: done, tests pass.", agent=aid, out=1200))]
    done = [{**e, "state": "done"} for e in journal["workflowProgress"]]
    t.append((455, f"{SID}/workflows/{WF}.json", {**journal, "workflowProgress": done, "status": "completed",
                                                  "durationMs": 215000, "totalTokens": 480000, "totalToolCalls": 61,
                                                  "agentCount": 3}))
    t.append((460, f"{SID}.jsonl", said(460, 3, "Built and pushed: the parser and the page.", out=500, read=90000)))
    t.sort(key=lambda x: x[0])
    return t


def write(root: Path, upto: float, done: int) -> int:
    """The timeline's lines up to ``upto`` seconds written into ``root``; how many are written now."""
    t = timeline()
    for n in range(done, len(t)):
        sec, rel, obj = t[n]
        if sec > upto:
            return n
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if rel.endswith(".jsonl"):
            with open(path, "a") as f:
                f.write(json.dumps(obj) + "\n")
        else:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(obj))
            tmp.replace(path)
    return len(t)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--into", default=str(HERE / "state" / "projects" / "demo"))
    ap.add_argument("--speed", type=float, default=4.0, help="the play's seconds per real second (4: about 2 minutes)")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    root = Path(a.into)
    note = root.parent.parent / "play.json"
    try:
        st = json.loads(note.read_text())
    except (OSError, ValueError):
        st = {"began": time.time(), "done": 0}
    upto = 1e9 if a.all else (time.time() - st["began"]) * a.speed
    global T0                     # relative to when the play began: its last line's time is the start, so (at --speed
    T0 = st["began"] - max(t[0] for t in timeline())   # above 1) no line is stamped later than it is written
    st["done"] = write(root, upto, st["done"])
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text(json.dumps(st))
    print(f"played {st['done']} of {len(timeline())} lines")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
