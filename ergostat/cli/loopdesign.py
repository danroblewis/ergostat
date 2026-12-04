"""``ergostat loop-design``: design a loop step by step (docs/proposals/designing-loops-step-by-step.md). Start from the
canonical loop for a goal (or the model's own, reduced), see what it does on a fixed test, and change it one move at a
time; each step is tried, judged against the step before and recorded with who made it. Simulation only: nothing in
the model or the world changes. The same verbs as the MCP tools and the page (``ergostat/loopdesign/record.py``)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .common import open_project

HELP = ("Design a loop step by step: new NAME --goal G [--reduce], next NAME, step NAME MOVE [ARGS], show NAME, play "
        "NAME, back NAME N, expand NAME, auto NAME, adopt NAME --print, list")


def register(sub, common) -> None:
    ld = sub.add_parser("loop-design", parents=[common], help=HELP, description=(
        "Design a loop step by step, on a fixed test (simulation only: nothing in the model or the world changes). "
        "The moves: tune BLOCK.KEY=V, tune-simc [tc=D], add-integral BLOCK [ti=D], add-limit BLOCK max=N [rate=R], "
        "add-delay BLOCK delay=D, use-onoff [until=V] [capacity=C], remove BLOCK, edit [--file F]; the truths of the "
        "world (reality, each starts a new epoch): dead-time PART=D, most PART=N, ramp PART=R, sensor-lag PART=D, "
        "noise FLOW=S. Each design is a file in loop-designs/ and an item of ergostat.loop-design."))
    ls = ld.add_subparsers(dest="verb")
    n = ls.add_parser("new", help="start a design: the canonical loop for a goal, or the model's own reduced")
    n.add_argument("name")
    n.add_argument("--goal", required=True)
    n.add_argument("--reduce", action="store_true", help="the model's own loop for the goal, reduced to controller, "
                   "valve, process and sensor; expand puts back what it left out")
    n.add_argument("--valve", default="person", choices=["person", "ai", "program"], help="the canonical valve's kind")
    n.add_argument("--stand-in", action="store_true", help="with --reduce: a block that decides and acts with no "
                   "declared law gets a stand-in (a proportional, gain 1), listed under stand-ins:")
    ls.add_parser("list", help="the loop designs")
    s = ls.add_parser("show", help="a design at a step: its scores, the step before's, its notes, its YAML")
    s.add_argument("name")
    s.add_argument("--step", type=int)
    s.add_argument("--yaml", action="store_true", help="the design's YAML only")
    x = ls.add_parser("next", help="what could be done next, each move already tried on the test")
    x.add_argument("name")
    x.add_argument("--part", help="only that block's moves")
    st = ls.add_parser("step", help="make one step: MOVE [ARGS], tried, judged and recorded")
    st.add_argument("name")
    st.add_argument("move")
    st.add_argument("args", nargs="*")
    st.add_argument("--why", default="")
    st.add_argument("--file", help="edit: the design's YAML from this file (default: loop-designs/NAME.loop-design.yaml)")
    b = ls.add_parser("back", help="the design as at step N, as a new step (nothing is deleted)")
    b.add_argument("name")
    b.add_argument("n", type=int)
    e = ls.add_parser("expand", help="put back the next part the reduction left out")
    e.add_argument("name")
    p = ls.add_parser("play", help="every step so far, in words, with a sketch of the stock over the test")
    p.add_argument("name")
    a = ls.add_parser("auto", help="the program designer: makes the best design move while one is better, at most N")
    a.add_argument("name")
    a.add_argument("--steps", type=int, default=3)
    ad = ls.add_parser("adopt", help="--print: the design's blocks as YAML to put in the model (nothing is written)")
    ad.add_argument("name")
    ad.add_argument("--step", type=int)
    ad.add_argument("--print", action="store_true", dest="print_")
    for q in (ld, n, s, x, st, b, e, a, p, ad):          # (before the verb or after it: never one overwriting the other)
        q.add_argument("--by", default=argparse.SUPPRESS, help="the agent making the step, when the model declares it "
                       "under agents: (default: the owner, a person)")
        if q is not ld:
            q.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    ld.set_defaults(fn=cmd_loop_design)


def cmd_loop_design(args) -> int:
    from .. import loopdesign as L
    from ..loopdesign import record as R
    verb = getattr(args, "verb", None)
    if not verb:
        print(f"ergostat loop-design: {HELP}", file=sys.stderr)
        return 2
    p = open_project(args)
    spec = p.model.spec
    js = getattr(args, "json", False)
    try:
        maker = L.maker_cli(spec, getattr(args, "by", None))
        if verb == "list":
            rows = L.listing(p)
            if js:
                print(json.dumps(rows, indent=2, default=str))
            elif not rows:
                print("no loop designs yet: ergostat loop-design new NAME --goal GOAL")
            for r in rows:
                print(f"{r['name']:<16} goal {r['goal']}, {r['steps']} step{'s' if r['steps'] != 1 else ''}; last: "
                      f"{r['said']} — by {r['by']} ({r['rung']}); {r['missed'] or ''}")
            return 0
        if verb == "new":
            got = L.new(p, args.name, args.goal, maker, args.reduce, args.valve, args.stand_in)
            return _out(js, got, _made_text(got, new=True))
        if verb == "show":
            got = L.show(p, args.name, args.step)
            if args.yaml:
                print(got["yaml"], end="")
                return 0
            return _out(js, {k: v for k, v in got.items() if k != "run"}, _show_text(got))
        if verb == "next":
            got = L.next_moves(p, args.name, args.part)
            return _out(js, got, _next_text(got))
        if verb == "step":
            text = Path(args.file).read_text() if args.file else None
            got = L.step(p, args.name, args.move, args.args, maker, args.why, text)
            return _out(js, got, _made_text(got))
        if verb == "back":
            got = L.back(p, args.name, args.n, maker)
            return _out(js, got, _made_text(got))
        if verb == "expand":
            got = L.expand(p, args.name, maker)
            return _out(js, got, _made_text(got))
        if verb == "play":
            print(L.play(p, args.name))
            return 0
        if verb == "auto":
            got = L.auto(p, args.name, args.steps)
            if js:
                print(json.dumps(got, indent=2, default=str))
                return 0
            for g in got:
                print(_made_text(g) if "verdict_said" in g else f"auto: {g['said']} (at step {g['n']})")
            return 0
        if verb == "adopt":
            if not args.print_:
                print("adopt: --print prints the blocks to put in the model; adopting as a model change is not built yet "
                      "(the owner or the Supervisor adopts)", file=sys.stderr)
                return 2
            print(L.adopt_print(p, args.name, args.step))
            return 0
    except L.DesignError as e:
        print(f"loop-design: {e}", file=sys.stderr)
        return 2
    del R
    return 2


def _out(js: bool, obj, text: str) -> int:
    if js:
        print(json.dumps(obj, indent=2, default=str))
    else:
        print(text)
    return 0


def _scores_line(s: dict) -> str:
    return "; ".join(s[k]["said"] for k in ("missed", "offset", "settles", "swings") if k in s)


def _made_text(got: dict, new: bool = False) -> str:
    lines = [f"{got['name']}: step {got['n']}: {got['said']}" + (f" (by {got['by']})" if got.get("by") else "")]
    if got.get("verdict_said"):
        lines.append(f"  {got['verdict_said']}")
    lines.append(f"  now: {_scores_line(got['scores'])}")
    for n in got.get("notes") or []:
        lines.append(f"  · {n}")
    if new and got.get("path"):
        lines.append("  to put back (expand): " + ", ".join(" ".join([op, *a]) for op, a in got["path"]))
    if got.get("file"):
        lines.append(f"  the design: {got['file']}")
    if new:
        lines.append(f"  next: ergostat loop-design next {got['name']}")
    return "\n".join(lines)


def _show_text(got: dict) -> str:
    lines = [f"{got['name']}: designing {got['goal']}'s loop · step {got['n']} of {got['of']} · by {got['by']} "
             f"({got['rung']}) · epoch {got['epoch']}" + (f" · {got['verdict_said']}" if got.get("verdict_said") else ""),
             f"  {got['said']}", ""]
    w = max((len(r["score"]) for r in got["table"]), default=8)
    lines.append(f"  {'score':<{w}}  {'now':<44}  step before")
    for r in got["table"]:
        lines.append(f"  {r['score']:<{w}}  {str(r['said']):<44}  {r['before'] or '—'}")
    lines.append("")
    for n in got["notes"]:
        lines.append(f"  · {n}")
    run = got.get("run")
    if run:
        from ..loopdesign import record as R
        from ..loopdesign import test as T
        from ..loopdesign.file import load_text
        res, _, _ = R.tried(load_text(got["yaml"]))
        if res is not None:
            lines.append("")
            lines += ["  " + x for x in T.sketch(res)]
            lines.append("  marks: " + "; ".join(f"{m['said']} at {_h(m['at'])}" for m in run["marks"]))
    lines.append("")
    lines.append("  steps:")
    for r in got["steps"]:
        lines.append(f"    {r['n']:>2}  {r['said'][:60]:<60}  {r['by']} ({r['rung']})  epoch {r['epoch']}  {r['verdict']}")
    if got.get("path_left"):
        lines.append("  left to put back (expand): " + ", ".join(" ".join([op, *a]) for op, a in got["path_left"]))
    if got.get("edited"):
        lines.append(f"  {got['edited']}")
    if got.get("file"):
        lines.append(f"  the design: {got['file']}")
    return "\n".join(lines)


def _h(s: float) -> str:
    from ..durations import human
    return human(s) if s else "0"


def _next_text(got: dict) -> str:
    lines = [f"{got['name']}, from step {got['n']}" + (f", {got['part']}'s moves" if got.get("part") else "")
             + ": each move already tried on the test", ""]
    for r in got["rows"]:
        lines.append(f"  {r['id']}")
        lines.append(f"      {r['said']}")
        lines.append(f"      {r['kind']}: {r['verdict_said'] or r['verdict']}")
    lines += [f"  {x}" for x in got.get("not_tried") or []]
    lines.append("")
    lines.append(f"  make one: ergostat loop-design step {got['name']} MOVE [ARGS]")
    return "\n".join(lines)
