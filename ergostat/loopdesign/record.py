"""A loop design as an object (docs/proposals/designing-loops-step-by-step.md, sections 6 and 7): an item of the built-in
projection ``ergostat.loop-design``, folded from its events, its steps recorded with who made them and their rung, the
design at each step in its event (the record is the design; the file is a copy for the owner to read and edit).

One function makes every step, whoever asks (the CLI, the MCP tools, the page, the program designer): ``step`` applies
the move, compiles, runs the test, scores, judges against the step before in the same epoch, records
``ergostat.loop-design.stepped`` and rewrites the file. A step never acts on the world, so nothing is held for approval."""

from __future__ import annotations

import difflib
import hashlib
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from ..spec.ir import LOOP_DESIGN
from . import moves as mv
from . import scores as sc
from . import test as tst
from .file import FOLDER, DesignError, compile_design, dump, goal_of, load_text, path_of

SOURCE = "ergostat"
STARTED, STEPPED, ADOPTED, ABANDONED = (f"{LOOP_DESIGN}.{x}" for x in ("started", "stepped", "adopted", "abandoned"))
CANDIDATES = 40                 # the most candidates ``next`` tries; the rest are said, never silently left out
KEPT_RUNS = 128
NAME_OK = __import__("re").compile(r"^[a-z][a-z0-9-]{0,62}$")

_LOCK = threading.Lock()
_RUNS: dict[str, tuple] = {}


@dataclass
class Maker:
    """Who made a step, and their rung (invariant 4: never just "agent")."""

    by: str
    rung: str

    def said(self) -> str:
        from ..assist import RUNG_WORDS
        return f"{self.by} ({RUNG_WORDS.get(self.rung, self.rung)})"


OWNER = Maker("the owner", "person")
PROGRAM = Maker("ergostat loop-design auto", "program")


def maker_cli(spec, by: str | None) -> Maker:
    """The CLI's maker: the owner (a person), unless ``--by`` names an agent the model declares; any other name is
    refused."""
    if not by:
        return OWNER
    a = (getattr(spec, "agents", None) or {}).get(by)
    if a is None:
        raise DesignError(f"--by {by}: not an agent the model declares under agents: (they are: "
                          f"{', '.join(getattr(spec, 'agents', {}) or {}) or 'none'})")
    return Maker(by, a.kind or "ai")


def maker_mcp(spec, by: str | None) -> Maker:
    """An MCP session's maker: the agent it names when the model declares it (its kind's rung), else an AI agent
    whose name is not declared."""
    a = (getattr(spec, "agents", None) or {}).get(by or "")
    if a is not None:
        return Maker(by, a.kind or "ai")
    return Maker("an undeclared agent", "ai")


def maker_page(who: str | None) -> Maker:
    return Maker(who or "the owner", "person")


# ---- the record

def item_of(name: str) -> str:
    return f"{LOOP_DESIGN}/{name}"


def events(p, name: str) -> list[dict]:
    return p.events.query(n=None, item=item_of(name), type=f"{LOOP_DESIGN}.*")


def steps_of(p, name: str) -> list[dict]:
    """Each step's event data, step 0 first (``yaml`` the design after it)."""
    out = []
    for e in events(p, name):
        if e["type"] in (STARTED, STEPPED):
            out.append({**e["data"], "at": e["time"]})
    return out


def names(p) -> list[str]:
    seen = []
    for e in p.events.query(n=None, type=STARTED):
        n = str(e.get("item") or "").split("/", 1)[-1]
        if n and n not in seen:
            seen.append(n)
    return seen


def design_at(p, name: str, n: int | None = None) -> tuple[dict, dict, list[dict]]:
    """(the design at step ``n`` (newest: None), that step's data, every step)."""
    st = steps_of(p, name)
    if not st:
        raise DesignError(f"no loop design {name}" + (f": there are {', '.join(names(p))}" if names(p) else ""))
    if n is None:
        cur = st[-1]
    else:
        cur = next((s for s in st if s["n"] == n), None)
        if cur is None:
            raise DesignError(f"no step {n}: the design has {len(st)} (0 to {st[-1]['n']})")
    return load_text(cur["yaml"]), cur, st


# ---- trying a design on its test

def tried(d: dict) -> tuple[tst.Result | None, dict, list[str]]:
    """(the test's result, its scores, notes), kept by the design's text: the same YAML and test give the same run."""
    key = hashlib.sha1(dump(d).encode()).hexdigest()
    with _LOCK:
        got = _RUNS.get(key)
    if got is not None:
        return got
    spec, errors, _ = compile_design(d)
    if spec is None:
        got = (None, {"valid": {"value": False, "said": "does not compile: " + "; ".join(errors[:2])}}, errors)
    else:
        try:
            res = tst.run(d, spec)
            got = (res, sc.scores(res), res.notes)
        except DesignError as e:
            got = (None, {"valid": {"value": False, "said": str(e)}}, [str(e)])
    with _LOCK:
        if len(_RUNS) >= KEPT_RUNS:
            _RUNS.pop(next(iter(_RUNS)))
        _RUNS[key] = got
    return got


def _brief(s: dict) -> dict:
    """Scores as recorded: each one's value and words."""
    return {k: {kk: v.get(kk) for kk in ("value", "said") if kk in v} for k, v in s.items() if isinstance(v, dict)}


def _row(step: dict) -> dict:
    s = step.get("scores") or {}
    return {"n": step["n"], "id": f"{step.get('name')}|{step['n']}", "verbs": ["back"],
            "said": step.get("said"), "kind": step.get("kind"), "epoch": step.get("epoch"),
            "by": step.get("by"), "rung": step.get("rung"), "verdict": step.get("verdict") or "",
            "verdict_said": step.get("verdict_said") or "",
            **{k: (s.get(k) or {}).get("value") for k in ("missed", "offset", "swings")}}


def _best(st: list[dict], epoch: int) -> int | None:
    best = None
    for s in st:
        if s.get("epoch") != epoch:
            continue
        if best is None or sc.key(s.get("scores") or {}) < sc.key(best.get("scores") or {}):
            best = s
    return best["n"] if best else None


def _file(p, name: str, d: dict, n: int, said: str) -> Path | None:
    root = _root(p)
    if root is None:
        return None
    path = path_of(root, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump(d, f"{path.relative_to(root)}: step {n}, {said}. The record holds every step; "
                            f"`ergostat loop-design step {name} edit` records an edit of this file."))
    return path


def _root(p) -> Path | None:
    m = getattr(p, "model", None)
    path = getattr(m, "path", None)
    return Path(path).parent if path else None


def _record(p, type_: str, name: str, data: dict) -> dict:
    return p.events.add(type_, item=item_of(name), source=SOURCE, data=data)


def _diff(a: dict | None, b: dict) -> str:
    if a is None:
        return ""
    return "".join(difflib.unified_diff(dump(a).splitlines(True), dump(b).splitlines(True), "before", "after", n=1))


# ---- the verbs

def new(p, name: str, goal: str, maker: Maker = OWNER, reduce: bool = False, valve: str = "person",
        stand_in: bool = False) -> dict:
    """Step 0: the canonical loop for ``goal``, or the model's own loop reduced to its most primitive form."""
    from .reduce import canonical, reduced
    if not NAME_OK.match(name or ""):
        raise DesignError(f"{name!r}: a name of lowercase letters, digits and dashes, starting with a letter")
    if steps_of(p, name):
        raise DesignError(f"there is a loop design {name} already: `ergostat loop-design show {name}`")
    spec = p.model.spec
    path: list = []
    if reduce:
        d, path, notes = reduced(name, spec, goal, stand_in)
        said = f"the model's loop for {goal}, reduced to controller, valve, process and sensor"
    else:
        d, notes = canonical(name, spec, goal, valve)
        said = f"the canonical loop for {goal}: a controller, a valve, the process, a sensor"
    spec_d, errors, _ = compile_design(d)
    if spec_d is None:
        raise DesignError("step 0 does not compile: " + "; ".join(errors[:3]))
    res, s, run_notes = tried(d)
    data = {"n": 0, "name": name, "goal": goal, "from": "model" if reduce else "canonical", "yaml": dump(d), "said": said,
            "kind": "design", "epoch": 1, "by": maker.by, "rung": maker.rung, "scores": _brief(s),
            "notes": notes + run_notes, "path": [[op, a] for op, a in path], "step": 0, "best": 0, "verdict": "",
            "verdict_said": "", "steps": _row({"n": 0, "name": name, "said": said, "kind": "design", "epoch": 1, "by": maker.by,
                                               "rung": maker.rung, "scores": s})}
    _record(p, STARTED, name, data)
    f = _file(p, name, d, 0, said)
    return {"name": name, "n": 0, "said": said, "scores": _brief(s), "notes": notes + run_notes,
            "file": str(f) if f else None, "path": data["path"]}


def step(p, name: str, op: str, args: list[str] | None = None, maker: Maker = OWNER, why: str = "",
         yaml_text: str | None = None) -> dict:
    """One step: the move made, compiled, tried, scored, judged and recorded (the module's docstring)."""
    args = list(args or [])
    if op == "back-to":
        if not args:
            raise DesignError("back-to N")
        return back(p, name, int(args[0]), maker, why)
    if op == "reduce":
        raise DesignError("reduce starts a design: `ergostat loop-design new NAME --goal G --reduce`")
    if op == "expand":
        return expand(p, name, maker, why)
    d, cur, st = design_at(p, name)
    if op == "edit" and yaml_text is None:
        root = _root(p)
        f = path_of(root, name) if root else None
        if f is None or not f.is_file():
            raise DesignError(f"edit: no file {f}; give --file")
        yaml_text = f.read_text()
    try:
        made = mv.apply(d, op, args, yaml_text)
    except (mv.MoveError, DesignError) as e:
        raise DesignError(str(e)) from None
    return _make(p, name, d, cur, st, made.op, made.args, made.kind, made.said, made.design, made.notes, maker, why,
                 epoch=cur["epoch"] + 1 if made.fresh else None,
                 verdict=("changed", "another goal is judged: a new epoch, not compared") if made.fresh else None)


def _make(p, name: str, was: dict, cur: dict, st: list[dict], op: str, args: list, kind: str, said: str, d: dict,
          notes: list[str], maker: Maker, why: str, epoch: int | None = None, verdict: tuple | None = None) -> dict:
    n = st[-1]["n"] + 1
    if epoch is None:
        epoch = cur["epoch"] + 1 if kind == "reality" else cur["epoch"]
    res, s, run_notes = tried(d)
    before = st[-1]
    if verdict is None:
        if kind == "reality":
            harder = op in mv.REALITY
            verdict = ("harder", "the test got harder: " + said) if harder else ("changed", "the test changed: not comparable")
        elif before.get("epoch") != epoch:
            verdict = ("", "a new epoch: not compared")
        else:
            prev_res, prev_s, _ = tried(load_text(before["yaml"]))
            verdict = sc.verdict(s, prev_s, res or prev_res) if (res or prev_res) is not None else ("", "")
    rows = st + [{"n": n, "epoch": epoch, "scores": s}]
    data = {"n": n, "name": name, "move": {"op": op, "args": args}, "kind": kind, "epoch": epoch, "said": said, "why": why,
            "by": maker.by, "rung": maker.rung, "yaml": dump(d), "diff": _diff(was, d), "scores": _brief(s),
            "before": before["n"], "verdict": verdict[0], "verdict_said": verdict[1], "notes": notes + run_notes,
            "step": n, "best": _best(rows, epoch)}
    data["steps"] = _row(data)
    _record(p, STEPPED, name, data)
    f = _file(p, name, d, n, said)
    return {"name": name, "n": n, "said": said, "kind": kind, "epoch": epoch, "by": maker.said(),
            "verdict": verdict[0], "verdict_said": verdict[1], "scores": _brief(s), "notes": notes + run_notes,
            "file": str(f) if f else None}


def back(p, name: str, n: int, maker: Maker = OWNER, why: str = "") -> dict:
    """Step ``n``'s loop (its blocks, stocks, flows and goals), as a new step (nothing deleted), tried on the test as it
    is now: ``test:`` and ``reality:`` stay the newest step's, so the step stays in this epoch and is judged against the
    step before like any other. When step ``n`` was tried on another test, its notes say what it keeps of now."""
    from .file import DESIGN_ONLY
    d, cur, st = design_at(p, name)
    old, at, _ = design_at(p, name, n)
    if n == cur["n"]:
        raise DesignError(f"step {n} is the design now: nothing to go back to")
    back_d = {k: v for k, v in old.items() if k not in DESIGN_ONLY} | {k: d[k] for k in DESIGN_ONLY if k in d}
    notes = []
    kept = [k for k in DESIGN_ONLY if old.get(k) != d.get(k)]
    if kept:
        import yaml
        now_words = "; ".join(yaml.safe_dump({k: d[k]}, default_flow_style=True, width=1000).strip()[1:-1]
                              for k in kept if k in d) or "none"
        notes.append(f"step {n}'s loop on the test as it is now: step {n} was tried in epoch {at.get('epoch')}, before "
                     f"{' and '.join(kept)} changed; kept from now: {now_words}. To go back to that test too, edit "
                     f"{' and '.join(kept)} in the file")
    same = {k: v for k, v in d.items() if k not in DESIGN_ONLY} == {k: v for k, v in old.items() if k not in DESIGN_ONLY}
    if same:
        raise DesignError(f"step {n}'s loop is the design's loop now: nothing to go back to")
    got = _make(p, name, d, cur, st, "back-to", [str(n)], "design", f"back to step {n}'s loop ({at.get('said')})",
                back_d, notes, maker, why)
    return got


def expand(p, name: str, maker: Maker = OWNER, why: str = "") -> dict:
    """The next part a reduction left out, put back (tried and judged like any step)."""
    st = steps_of(p, name)
    if not st:
        raise DesignError(f"no loop design {name}")
    path = st[0].get("path") or []
    done = sum(1 for s in st if (s.get("move") or {}).get("op") == "expand")
    if done >= len(path):
        raise DesignError("nothing left to put back: the design is the model's loop again" if path else
                          f"{name} was not reduced from the model: nothing to put back")
    op, args = path[done]
    d, cur, _ = design_at(p, name)
    try:
        made = mv.apply(d, op, list(args))
    except mv.MoveError as e:
        raise DesignError(f"expand: {e}") from None
    put = next((a[5:] for a in args if str(a).startswith("name=")), None)
    mb = (getattr(p.model.spec, "blocks", {}) or {}).get(put) if put else None
    if mb is not None and getattr(mb, "description", "") and put in (made.design.get("blocks") or {}):
        made.design["blocks"][put]["description"] = mb.description      # (the model's own words, as it was written)
    return _make(p, name, d, cur, st, "expand", [op, *args], made.kind, "put back: " + made.said, made.design,
                 made.notes, maker, why)


def _left(st: list[dict]) -> list:
    """What a reduction left out and expand has not yet put back, in order."""
    return (st[0].get("path") or [])[sum(1 for x in st if (x.get("move") or {}).get("op") == "expand"):]


def show(p, name: str, n: int | None = None) -> dict:
    d, cur, st = design_at(p, name, n)
    res, s, notes = tried(d)
    before = next((x for x in reversed(st) if x["n"] < cur["n"] and x.get("epoch") == cur.get("epoch")), None)
    prev = tried(load_text(before["yaml"]))[1] if before else None
    root = _root(p)
    edited = None
    if root and n is None:
        f = path_of(root, name)
        if f.is_file():
            try:
                if load_text(f.read_text()) != d:
                    edited = (f"edited since step {cur['n']}: `ergostat loop-design step {name} edit` records it")
            except DesignError as e:
                edited = f"the file does not read: {e}"
    epoch = st[-1].get("epoch")
    return {"name": name, "goal": st[0].get("goal"), "from": st[0].get("from"), "n": cur["n"], "of": st[-1]["n"],
            "said": cur.get("said"), "by": cur.get("by"), "rung": cur.get("rung"), "kind": cur.get("kind"),
            "epoch": cur.get("epoch"), "verdict": cur.get("verdict"), "verdict_said": cur.get("verdict_said"),
            "scores": _brief(s), "table": sc.table(s, prev), "notes": notes, "step_notes": cur.get("notes") or [],
            "yaml": cur["yaml"], "steps": [_row(x) for x in st], "best": _best(st, epoch), "edited": edited,
            "path_left": (st[0].get("path") or [])[sum(1 for x in st if (x.get("move") or {}).get("op") == "expand"):],
            "file": str(path_of(root, name)) if root else None,
            "run": res.as_dict() if res is not None else None}


def next_moves(p, name: str, part: str | None = None, n: int | None = None) -> dict:
    """Each candidate move from the design now, already tried on the test, with what it would change."""
    d, cur, st = design_at(p, name, n)
    res, now, _ = tried(d)
    cands = mv.candidates(d, part or None)
    rows, over = [], []
    for i, (op, args) in enumerate(cands):
        if i >= CANDIDATES:
            over.append(mv.typed(op, args))
            continue
        rows.append(tried_move(d, res, now, op, args))
    left = _left(st)
    if left and (n is None or cur["n"] == st[-1]["n"]):
        op, args = left[0]
        try:
            made = mv.apply(d, op, list(args))
        except mv.MoveError as e:
            rows.append({"id": "expand", "move": "expand", "args": [], "said": f"put back the next part: {e}",
                         "kind": "design", "part": None, "verdict": "refused", "verdict_said": str(e), "verbs": []})
        else:
            r2, s2, _ = tried(made.design)
            word, said = sc.verdict(s2, now, r2 or res) if (r2 or res) is not None else ("", "")
            rows.insert(0, {"id": "expand", "move": "expand", "args": [], "said": "put back the next part: " + made.said,
                            "kind": "expand", "part": made.part, "verdict": word, "verdict_said": said,
                            **{k: (s2.get(k) or {}).get("value") for k in sc.LOWER},
                            **{f"{k}_said": (s2.get(k) or {}).get("said") for k in sc.LOWER},
                            **{f"{k}_now": (now.get(k) or {}).get("value") for k in sc.LOWER},
                            "scores": _brief(s2), "verbs": ["make"]})
    design_rows = sorted((r for r in rows if r["kind"] == "design" and r["verdict"] != "refused"),
                         key=lambda r: sc.key(r.get("scores") or {}))
    design_rows = [r for r in rows if r["kind"] == "expand"] + design_rows
    rest = [r for r in rows if r not in design_rows]
    return {"name": name, "n": cur["n"], "part": part or None, "rows": design_rows + rest,
            "not_tried": [f"{x}: not tried (over the budget of {CANDIDATES})" for x in over]}


def tried_move(d: dict, res, now: dict, op: str, args: list[str]) -> dict:
    """One move from ``d`` tried on the test, as a row of the next moves: its verdict against now (``res``, ``now``:
    ``d``'s run and scores), or refused with why."""
    try:
        made = mv.apply(d, op, args)
    except (mv.MoveError, DesignError) as e:
        return {"id": mv.typed(op, args), "move": op, "args": args, "said": f"{op} {' '.join(args)}",
                "kind": "design", "part": None, "verdict": "refused", "verdict_said": str(e), "verbs": []}
    r2, s2, _ = tried(made.design)
    if made.kind == "reality":
        word, said = "harder", "the test gets harder"
    elif made.fresh:
        word = "changed"
        ok = (s2.get("valid") or {}).get("value", True)
        said = ("another goal is judged: a new epoch, not compared; on it: "
                + ("; ".join((s2.get(k) or {}).get("said") or "" for k in ("missed", "offset") if s2.get(k)) if ok
                   else "it does not run to the end: " + str((s2.get("valid") or {}).get("said"))))
    else:
        word, said = sc.verdict(s2, now, r2 or res) if (r2 or res) is not None else ("", "")
    return {"id": mv.typed(op, args), "move": op, "args": args, "said": made.said, "kind": made.kind,
            "part": made.part, "verdict": word, "verdict_said": said,
            **{k: (s2.get(k) or {}).get("value") for k in sc.LOWER},
            **{f"{k}_said": (s2.get(k) or {}).get("said") for k in sc.LOWER},
            **{f"{k}_now": (now.get(k) or {}).get("value") for k in sc.LOWER},
            "scores": _brief(s2), "verbs": ["make"]}


def auto(p, name: str, most: int = 3) -> list[dict]:
    """The program designer: tries every design candidate, makes the best when it is better than now, and stops when
    none is, or after ``most`` steps. Never a reality move, never an edit, never the test: it cannot make the test
    easier."""
    made = []
    for _ in range(max(0, most)):
        d, cur, _ = design_at(p, name)
        res, now, _ = tried(d)
        best = None
        for op, args in mv.candidates(d):
            if op not in mv.DESIGN_OPS:
                continue
            try:
                m = mv.apply(d, op, args)
            except mv.MoveError:
                continue
            if m.kind != "design" or m.fresh:             # (another goal judged: not comparable, never auto's)
                continue
            r2, s2, _ = tried(m.design)
            if r2 is None:
                continue
            # (made only when its verdict against now is better: no score worse, by the same rule a step is judged)
            if sc.verdict(s2, now, r2)[0] != "better":
                continue
            if best is None or sc.better_than(s2, best[2], r2):
                best = (op, args, s2)
        if best is None:
            made.append({"said": "no move is better than now on every score: stopped", "n": cur["n"]})
            break
        made.append(step(p, name, best[0], best[1], PROGRAM, "of the moves judged better than now (no score worse), "
                                                               "the best by the order: missed, offset, swings, rebound, "
                                                               "effort"))
    return made


def play(p, name: str) -> str:
    """Every step so far, in words, with a text sketch of the stock over the test."""
    st = steps_of(p, name)
    if not st:
        raise DesignError(f"no loop design {name}")
    out = [f"loop design {name}: goal {st[0].get('goal')}, {len(st)} step{'s' if len(st) != 1 else ''}"]
    for s in st:
        d = load_text(s["yaml"])
        res, sco, _ = tried(d)
        v = f" — {s['verdict_said']}" if s.get("verdict_said") else ""
        out.append("")
        out.append(f"step {s['n']} (epoch {s.get('epoch')}), by {s.get('by')} ({s.get('rung')}): {s.get('said')}{v}")
        if s.get("why"):
            out.append(f"  why: {s['why']}")
        out.append("  " + "; ".join(sco[k]["said"] for k in ("missed", "offset", "swings") if k in sco))
        if res is not None:
            out += ["  " + x for x in tst.sketch(res, 56, 6)]
    return "\n".join(out)


def adopt_print(p, name: str, n: int | None = None) -> str:
    """The design's blocks, and the stocks, flows and goals it added, as YAML to put in the model; never ``test:``,
    ``reality:`` or ``stand-ins:``. Nothing is written."""
    from .file import model_of
    from .reduce import block_yaml
    d, cur, st = design_at(p, name, n)
    spec = p.model.spec
    m = model_of(d)
    first = load_text(st[0]["yaml"]).get("blocks") or {}
    for x, v in (m.get("blocks") or {}).items():          # (the model's own words, unless the designer wrote new ones)
        if x in spec.blocks and isinstance(v, dict):
            theirs = block_yaml(spec.blocks[x])
            for w in WORDS:
                if w in v and v[w] == (first.get(x) or {}).get(w) and v[w] != theirs.get(w):
                    if theirs.get(w) is None:
                        v.pop(w)
                    else:
                        v[w] = theirs[w]
    out: dict = {}
    changed: list[str] = []
    for k in ("parameters", "stocks", "auxiliaries", "flows", "goals", "blocks", "agents"):
        mine = m.get(k) or {}
        theirs = {"parameters": getattr(spec, "parameters", None) or {}, "stocks": spec.stocks,
                  "auxiliaries": spec.auxiliaries, "flows": spec.flows, "goals": spec.goals,
                  "blocks": spec.blocks, "agents": spec.agents}[k]
        new = {}
        for x, v in mine.items():
            if x not in theirs:
                new[x] = v
            elif k == "blocks" and not _same_block(theirs[x], v):
                new[x] = v
            elif k in ("goals", "flows", "auxiliaries") and isinstance(v, dict) and (why := _changed(k, theirs[x], v)):
                new[x] = v
                changed.append(f"{k[:-1] if k != 'auxiliaries' else 'auxiliary'} {x} ({why})")
        if new:
            out[k] = new
    for si in (d.get("stand-ins") or {}):
        (out.get("blocks") or {}).pop(si, None)
    warn = []
    valve = None
    sp, _, _ = compile_design(d)
    if sp is not None:
        valve, _ = tst.valve_of(sp, goal_of(d))
    if valve and valve in spec.blocks and spec.blocks[valve].type == "program":
        warn.append(f"# {valve} is told a rate; the design assumes it moves at that rate: make sure its program reads "
                    f"ERGOSTAT_COMMAND")
    elif valve:
        warn.append(f"# {valve} is told a rate (ERGOSTAT_COMMAND); the design assumes it moves at that rate: make sure "
                    f"its ask or program says so")
    if d.get("stand-ins"):
        warn.append(f"# left out, stand-ins (never adopted): {', '.join(d['stand-ins'])}")
    if changed:
        warn.append(f"# changed from the model's, to replace it: {', '.join(changed)}")
    head = f"# loop design {name}, step {cur['n']}: {cur.get('said')}. Not written: paste what you want into the model."
    return "\n".join([head, *warn, dump(out).rstrip()])


def _changed(kind: str, theirs, mine: dict) -> str:
    """How the design's goal, flow or auxiliary differs from the model's (empty: the same, words aside)."""
    if kind == "goals":
        part = next((f"{k}.{mine[k]}" for k in ("stock", "auxiliary", "flow") if mine.get(k)), None)
        if part and part != str(theirs.of):
            return f"now holds {part[part.index('.') + 1:]}"
        if mine.get("hold") is not None and str(mine["hold"]).replace(" ", "") != str(theirs.hold).replace(" ", ""):
            return f"hold {mine['hold']}"
        return ""
    if kind == "flows":
        if (mine.get("sensor") or mine.get("sensors")) and not getattr(theirs, "sensors", None):
            return "now measured: a sensor on it"
        return ""
    eq = theirs.equation.text if getattr(theirs, "equation", None) else None
    return "its equation" if mine.get("equation") and str(mine["equation"]) != str(eq) else ""


WORDS = ("description", "ask", "prompt", "instructions")      # a block's words: the model's kept when adopting


def _same_block(b, mine: dict) -> bool:
    """Whether the design's block is the model's as written (its words aside)."""
    from .reduce import block_yaml
    strip = lambda x: {k: v for k, v in x.items() if k not in WORDS}           # noqa: E731
    theirs = block_yaml(b)
    try:
        return strip(theirs) == strip(yaml_round(mine))
    except Exception:                                    # noqa: BLE001
        return False


def yaml_round(x: dict) -> dict:
    import yaml
    return yaml.safe_load(yaml.safe_dump(x))


def listing(p) -> list[dict]:
    rows = []
    for n in names(p):
        st = steps_of(p, n)
        if not st:
            continue
        last = st[-1]
        rows.append({"name": n, "goal": st[0].get("goal"), "from": st[0].get("from"), "steps": len(st),
                     "said": last.get("said"), "by": last.get("by"), "rung": last.get("rung"),
                     "verdict_said": last.get("verdict_said"), "at": last.get("at"),
                     "missed": ((last.get("scores") or {}).get("missed") or {}).get("said")})
    return rows


def ignored(path: Path) -> bool:
    """Whether a file is a loop design's (never a model's, never included)."""
    return FOLDER in Path(path).parts


def now() -> float:
    return time.time()
