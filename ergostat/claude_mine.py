"""The process Claude Code sessions follow, mined from their transcripts: content-free statistics only
(examples/claude-code-loop; docs/CLAUDE-CODE-LOOP.md).

``python -m ergostat.claude_mine --root ~/.claude/projects/<one project> [--all] [--days 30] [--json out.json]``

It reads transcripts **read-only**, labels each with ``claude_objects`` (tool kinds, phases, the objects held), cuts
each into **episodes** (from one prompt of the owner's to the next; a subagent's transcript is one), and prints, for
the episodes that edited a file, what is common to them: how they ended (``claude_objects.outcome``), how many calls
and minutes they took, the phases in order and how often each follows another, and how often the owner prompted again
soon after one that ended with work open. It keeps and prints **no text**: no prompt, path, command or output; only
tool kinds, phase names, counts and times."""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import claude_objects as co

SAYS = re.compile(rb'"type":\s*"(?:assistant|user)"')
TS = re.compile(rb'"timestamp":\s*"([^"]+)"')
SOON = 600                       # seconds: the owner prompting again this soon after an episode ended


def _epoch(raw: bytes) -> float | None:
    m = TS.search(raw[:600]) or TS.search(raw[-600:])
    if not m:
        return None
    try:
        return datetime.fromisoformat(m.group(1).decode().replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def episodes(path: Path) -> list[dict]:
    """One transcript's episodes, each content-free: its calls by kind, its phases, its outcome, its times."""
    st = co.fresh()
    st["trace"] = []
    out: list[dict] = []
    ep = {"phase_at": 0, "start": "", "first": None, "last": None, "kinds": Counter()}

    def finish(phases: list[str], next_at: float | None) -> None:
        k = ep["kinds"]
        if not sum(k.values()) and ep["first"] is None:
            return
        seq = co.compress(phases)
        out.append({"calls": sum(k.values()), "kinds": dict(k), "phases": seq, "end": seq[-1] if seq else "",
                    "outcome": co.outcome(st), "fixes": sum(1 for p in seq if p == "fix"),
                    "seconds": (ep["last"] - ep["first"]) if ep["first"] and ep["last"] else None,
                    "next_gap": (next_at - ep["last"]) if next_at and ep["last"] else None,
                    "edits": k.get("edit", 0), "verifies": k.get("verify", 0), "commits": k.get("commit", 0)})

    try:
        f = open(path, "rb")
    except OSError:
        return []
    with f:
        for raw in f:
            if not SAYS.search(raw):
                continue
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            t = _epoch(raw)
            prompts, phase_before, phase_len = st["prompts"], st["phase"], len(st["trace"])
            if d.get("type") == "assistant":
                for c in (d.get("message") or {}).get("content") or []:
                    if isinstance(c, dict) and c.get("type") == "tool_use":
                        inp = c.get("input") if isinstance(c.get("input"), dict) else {}
                        at = str(d.get("cwd") or "") or st["cwd"]
                        ep["kinds"][co.kind_of(str(c.get("name") or ""), inp, at, st["cwd"] or at)] += 1
            co.label(d, st)
            st["news"] = []
            if st["prompts"] != prompts:                      # a new prompt: the episode before it (if any) ended
                if prompts:
                    finish([ep["start"]] + st["trace"][ep["phase_at"]:phase_len] + [phase_before], t)
                ep.update(phase_at=len(st["trace"]), start=st["phase"], first=t, last=t, kinds=Counter())
                continue
            if t:
                ep["first"] = ep["first"] or t
                ep["last"] = t
    finish([ep["start"]] + st["trace"][ep["phase_at"]:] + [st["phase"]], None)
    return out


def files(root: Path, all_: bool, days: float, most: int) -> list[tuple[str, Path]]:
    """The transcripts to read: (session or subagent, path), the newest first."""
    roots = [p for p in root.iterdir() if p.is_dir()] if all_ else [root]
    cut = time.time() - days * 86400
    got = []
    for r in roots:
        for p in r.glob("*.jsonl"):
            got.append(("session", p))
        for p in r.glob("*/subagents/**/agent-*.jsonl"):
            got.append(("subagent", p))
    got = [(k, p) for k, p in got if _mtime(p) >= cut]
    got.sort(key=lambda kp: -_mtime(kp[1]))
    return got[:most]


def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def _q(xs: list[float]) -> dict:
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return {"n": 0}
    pick = lambda q: xs[min(len(xs) - 1, int(q * len(xs)))]   # noqa: E731
    return {"n": len(xs), "median": round(statistics.median(xs), 1), "p25": round(pick(.25), 1),
            "p75": round(pick(.75), 1), "p90": round(pick(.9), 1)}


def summarise(eps: list[dict]) -> dict:
    """What the episodes that edited a file have in common, by how they ended."""
    coding = [e for e in eps if e["edits"]]
    by = {}
    for o in ("committed", "verified", "unverified", "failing"):
        es = [e for e in coding if e["outcome"] == o]
        soon = [e for e in es if e["next_gap"] is not None]
        by[o] = {"episodes": len(es), "calls": _q([e["calls"] for e in es]),
                 "minutes": _q([e["seconds"] / 60 for e in es if e["seconds"] is not None]),
                 "edits": _q([e["edits"] for e in es]), "verifies": _q([e["verifies"] for e in es]),
                 "with_fix_loop": round(sum(1 for e in es if e["fixes"]) / len(es), 2) if es else None,
                 "ended_in": dict(Counter(e["end"] for e in es).most_common()),
                 "prompted_again_soon": round(sum(1 for e in soon if e["next_gap"] <= SOON) / len(soon), 2)
                 if soon else None}
    trans = Counter()
    for e in coding:
        for a, b in zip(e["phases"], e["phases"][1:]):
            trans[f"{a} -> {b}"] += 1
    first_verify = []
    for e in coding:
        if "verify" in e["phases"]:
            first_verify.append(e["phases"].index("verify"))
    shapes = Counter(" ".join(_shape(e["phases"])) for e in coding)
    calls_in = {p: _q([e["kinds"].get(k, 0) for e in coding]) for p, k in
                (("explore", "explore"), ("edit", "edit"), ("verify", "verify"), ("run", "run"),
                 ("delegate", "delegate"), ("plan", "plan"))}
    return {"episodes": len(eps), "coding_episodes": len(coding), "no_edit_episodes": len(eps) - len(coding),
            "by_outcome": by, "transitions": dict(trans.most_common(30)), "shapes": dict(shapes.most_common(12)),
            "calls_of_kind": calls_in}


def _shape(phases: list[str]) -> list[str]:
    """An episode's phases with orient/plan/delegate folded into ``orient``, and repeats said once: its shape."""
    m = {"plan": "orient", "delegate": "orient"}
    return co.compress([m.get(p, p) for p in phases])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m ergostat.claude_mine", description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", required=True, help="one Claude Code project folder (or, with --all, the projects folder)")
    ap.add_argument("--all", action="store_true", help="every project folder under --root")
    ap.add_argument("--days", type=float, default=30, help="transcripts changed within this many days (30)")
    ap.add_argument("--most", type=int, default=4000, help="at most this many transcripts, the newest (4000)")
    ap.add_argument("--json", help="also write the summary as JSON here")
    a = ap.parse_args(argv)
    root = Path(os.path.expanduser(a.root))
    t0 = time.time()
    eps: dict[str, list] = {"session": [], "subagent": []}
    got = files(root, a.all, a.days, a.most)
    for kind, p in got:
        eps[kind] += episodes(p)
    out = {"transcripts": len(got), "seconds": round(time.time() - t0, 1),
           "sessions": summarise(eps["session"]), "subagents": summarise(eps["subagent"])}
    text = json.dumps(out, indent=1)
    if a.json:
        Path(a.json).write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
