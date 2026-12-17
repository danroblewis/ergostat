"""The migration of a model query's text to the model algebra's words (docs/proposals/model-algebra.md, revision 4:
sections 7.5 and 16, and 20's "the rewrite script's rules"): the one implementation, used by ``ergostat check`` (a
deprecated spelling is a note with its rewrite), by ``ergostat check --migrate-queries`` (the rewrites of a model's
dashboards, and of the shipped designs, presets and templates, shown and on ``--write`` written) and by the model
algebra's corpus (tests/model_algebra/spelling.py).

``rewrite(old)`` gives the text in the new words and the names of the rules that changed it. Each rule is one row of
the doc's tables:

| today | new | rule |
|---|---|---|
| ``where kind = X`` on parts | ``Xs`` (the plural noun) | 7.1, 7.5 |
| ``where kind in (X, Y)`` | ``Xs, Ys`` | 7.1 |
| ``where kind = X and state = S`` (a rung, ``failing``, ``not internal`` ...) | ``Xs S`` (words after the noun) | 7.3 |
| ``where kind = X and scope = S`` | ``Xs in S`` | 7.3, 7.6 |
| ``where kind = X and`` a comparison or pattern | ``Xs \\| where …`` | 7.4 |
| ``where kind = X and name = V`` (goal, materialization, block, item, loop, budget, system) | ``X V`` (the singular) | 7.2 |
| ``where kind = X and name = V`` (any other kind, V a literal) | ``keep X.V`` | 7.5 |
| ``X V \\| where kind = X \\| …`` (after the singular) | ``X V \\| …`` (its focus) | 16 |
| ``where id = $V`` | ``keep $V`` | 7.5 |
| ``where in S`` | ``system S`` | 7.2 (D5) |
| ``drop where internal`` | ``drop internal`` | 7.5, 16 |
| ``drop where kind = X`` | ``drop Xs`` | 20.1 |
| ``loops`` as a listing | ``feedback`` | 6.2, D2 |
| ``loops`` before a drawing or a selecting step | ``loops through …`` | 6.2, D2 |
| ``as K (first N, …)`` (the bracket after ``as``) | ``first N \\| as K …`` (a data step before, the rest words) | 2026-12-16 |

A ``where`` on rows (after a converting step) is never touched: it keeps its meaning (7.4).

**What is left alone** (``left``), each with why, so a saved page keeps its answer:

- the singular before ``as table``, a drawing or no ``as``, with no converting step it hands its focus to: ``all |
  where kind = goal and name = X | as table`` is one row today, and ``all | goal X | as table`` is X's control loop,
  its nine parts (the corpus found 5 saved tables that change so: tests/model_algebra/goldens/saved.json). Its
  ``where kind = …`` stays (an alias for good, D13);
- the singular before a converting step that reads more than its focus (``goal X | events`` is the loop's cover,
  ``materialization P | events`` its parts' too: 4.3);
- a condition with ``or``, brackets, or a quoted ``and``; a step the rules do not know.

Neither the parser nor the evaluator is asked: this works on the text, step by step (a step is the text between
top-level pipes), as the doc's rules are written. ``readable(text)`` asks the installed parser whether it reads the new
form, so a rewrite is suggested and written only once the engine that reads it is installed."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

KIND_NOUN = {"goal": "goals", "block": "blocks", "stock": "stocks", "flow": "flows", "sensor": "sensors",
             "valve": "valves", "controller": "controllers", "auxiliary": "auxiliaries", "parameter": "parameters",
             "materialization": "materializations", "system": "systems", "budget": "budgets", "daemon": "daemons"}
NOUN_KIND = {v: k for k, v in KIND_NOUN.items()}
SINGULAR = ("goal", "materialization", "block", "item", "loop", "budget", "system")
STATES = ("met", "correcting", "stuck", "unmeasured")               # a goal's state words (7.3)
RUNGS = ("person", "ai", "narrow-ai", "decision", "program", "rule")  # a block's rung words
READINGS = ("internal", "inferred", "failing", "daemon", "alarm", "quiet", "ran", "drawn")   # yes-or-no readings
# today's converting (expand) steps, frozen as today's parser has them (parse.py EXPAND at bdc68adb8): what follows one
# of them is rows, not parts, so a ``where`` there is on rows. The migration reads today's words, so the list is today's.
EXPAND = ("states", "stays", "fields", "items", "moves", "kinds", "runs", "sessions", "events", "definition", "inbox",
          "steps", "funnel", "loops", "follow", "field", "attention", "refused", "spans", "relations", "parts",
          "decisions", "crossings", "alarms", "compare", "placed", "proposals", "numbers", "buckets", "counted",
          "costs", "with", "assist", "questions", "made", "compared", "next", "lineage", "writers", "readers",
          "causes", "caused", "neighbours", "associations", "feedback", "episodes", "queue", "moved", "scopes",
          "happened", "assumptions",
          # (section 21's converting steps: a where after them tests their rows, never parts)
          "count", "rate", "sum", "mean", "min", "max", "p50", "p90", "say")
DRAWINGS = ("dynamics", "control", "process", "blocks", "diagram")
SELECTING = ("connecting", "path", "around", "goal", "loop", "item", "about", "materialization", "budget", "keep", "drop")
# what a singular hands its focus to (7.2, 20.2): a one-row answer or a reading, and the converting steps that read
# only the focus. Any other converting step reads the whole submodel's cover (a goal's events are its loop's: 4.3).
FOCUS_SHAPES = ("document", "series")
FOCUS_STEPS = {
    "goal": ("steps", "funnel", "parts", "decisions", "crossings", "alarms", "proposals", "progress"),
    "block": ("runs", "sessions", "made", "compared", "definition", "events"),
    "materialization": ("items", "states", "moves", "fields", "kinds", "counted"),
}
LEFT_FOCUS = "left: a singular here would answer its whole submodel, not the one part (7.2; the corpus's saved tables)"


@dataclass
class Rewrite:
    """One query's migration: its text in the new words, the rules that changed it, and why any step was left."""
    old: str
    new: str
    rules: list[str] = field(default_factory=list)
    left: list[str] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.rules)


def split(text: str) -> list[str]:
    """The steps of a query: the text between pipes outside brackets and quotes, each stripped, comments dropped."""
    text = "\n".join(line.split("#", 1)[0] if "'" not in line.split("#", 1)[0] else line
                     for line in text.splitlines())
    out, depth, cur, quote = [], 0, [], None
    for ch in text:
        if quote:
            cur.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "'\"":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "|" and depth == 0:
            out.append(" ".join("".join(cur).split()))
            cur = []
            continue
        cur.append(ch)
    out.append(" ".join("".join(cur).split()))
    return out


def join(steps: list[str]) -> str:
    return " | ".join(steps)


def commented(text: str) -> bool:
    """Whether the text has a ``#`` comment (outside quotes): its rewrite drops it, so it is not written unasked."""
    quote = None
    for ch in text:
        if quote:
            quote = None if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch == "#":
            return True
    return False


def _word(step: str) -> str:
    return step.split(" ", 1)[0] if step else ""


def _render(steps: list[str]) -> str | None:
    last = steps[-1] if steps else ""
    return last.split()[1] if last.startswith("as ") and len(last.split()) > 1 else None


def focused(kind: str, after: list[str]) -> bool:
    """Whether the steps ``after`` a singular of ``kind`` read only its focus (7.2): the first converting step one of
    those the focus answers, or, with none, a rendering of one row or of readings (``as document``, ``as series``)."""
    for s in after:
        w = _word(s)
        if w in EXPAND:
            return w in FOCUS_STEPS.get(kind, ())
    return _render(after) in FOCUS_SHAPES


# ---------------------------------------------------------------- the rules
_BRACKETED = re.compile(r"as\s+([a-z][\w-]*(?:\s+[\w-]+)*?)\s*\(([^()]*)\)")
DATA_PHRASES = ("first",)            # a bracket's phrases that changed the data: a step before as now


def unbracket(head: str, inside: str) -> tuple[list[str], str] | None:
    """A rendering written with the old bracket after it (``graph``, ``nodes as schema``; the owner, 2026-12-16: one
    way to choose a rendering, words after ``as``) in the words: the steps that go before ``as`` (``first 5``: what
    changes the data) and the rendering with its words (``graph nodes as schema``). None when the bracket is empty."""
    phrases = [" ".join(x.split()) for x in inside.split(",") if x.strip()]
    if not phrases:
        return None
    steps = [x for x in phrases if x.split(" ", 1)[0] in DATA_PHRASES]
    words = [x for x in phrases if x not in steps]
    return steps, " ".join([" ".join(head.split()), *words])


def _rewrite_bracket(step: str) -> list[str] | None:
    """``as K (first N, fields M)`` as ``first N | as K fields M``; None when the step has no bracket after its
    rendering (a fork, ``as (…)``, is left: its members' brackets are rewritten by hand)."""
    m = _BRACKETED.fullmatch(step)
    if not m:
        return None
    got = unbracket(m[1], m[2])
    return None if got is None else [*got[0], f"as {got[1]}"]


_AND = re.compile(r"\s+and\s+")


def _conjuncts(cond: str) -> list[str] | None:
    """A condition's ``and``-joined parts, or None when it has ``or``, brackets or quotes holding ``and``."""
    if re.search(r"\bor\b", cond) or "(" in cond.replace("in (", "") or "'" in cond and " and " in cond.split("'")[1]:
        return None
    return [c.strip() for c in _AND.split(cond)]


def _quality(c: str) -> str | None:
    """One conjunct as a quality word after the noun (7.3), or None when it is not one."""
    m = re.fullmatch(r"(not\s+)?([\w-]+)", c)
    if m and m[2] in READINGS:
        return f"{'not ' if m[1] else ''}{m[2]}"
    m = re.fullmatch(r"(state|rung)\s*(=|!=)\s*([\w-]+)", c)
    if m and (m[3] in STATES if m[1] == "state" else m[3] in RUNGS):
        return f"{'not ' if m[2] == '!=' else ''}{m[3]}"
    m = re.fullmatch(r"(state|rung)\s+in\s+\(([^)]*)\)", c)
    if m:
        vals = [v.strip() for v in m[2].split(",")]
        if all(v in (STATES if m[1] == "state" else RUNGS) for v in vals):
            return ", ".join(vals)
    m = re.fullmatch(r"scope\s*=\s*(\$?[\w.-]+)", c)
    if m:
        return f"in {m[1]}"
    return None


def _rewrite_where(step: str, after: list[str], used: list[str], left: list[str]) -> list[str]:
    """``where kind = X ...`` on parts as a noun with its qualities, any rest a ``where``; or a singular for a name."""
    cond = step[len("where "):].strip()
    parts = _conjuncts(cond)
    if parts is None:
        return [step]
    kinds = None
    for c in parts:
        m = re.fullmatch(r"kind\s*=\s*([\w-]+)", c) or re.fullmatch(r"kind\s+in\s+\(([^)]*)\)", c)
        if m:
            got = [k.strip() for k in m[1].split(",")]
            if all(k in KIND_NOUN for k in got):
                kinds = (c, got)
            break
    if kinds is None:
        m = re.fullmatch(r"id\s*=\s*(\$[\w.-]+)", cond)
        if m:
            used.append("where id = $V -> keep $V")
            return [f"keep {m[1]}"]
        m = re.fullmatch(r"in\s*=?\s*(\$?[\w.-]+)", cond)
        if m:
            used.append("where in S -> system S")
            return [f"system {m[1]}"]
        return [step]
    rest = [c for c in parts if c != kinds[0]]
    named = [c for c in rest if re.fullmatch(r"name\s*=\s*\S+", c)]
    if named and len(kinds[1]) == 1:
        name = named[0].split("=", 1)[1].strip().strip("'\"")
        k = kinds[1][0]
        others = [c for c in rest if c not in named]
        if k in SINGULAR:
            if not focused(k, after):
                left.append(f"{step}: {LEFT_FOCUS}")
                return [step]
            used.append("where kind = X and name = V -> X V (the singular, its focus)")
            return [f"{k} {name}"] + ([f"where {' and '.join(others)}"] if others else [])
        if not name.startswith("$"):
            used.append("where kind = X and name = V -> keep X.V")
            return [f"keep {k}.{name}"] + ([f"where {' and '.join(others)}"] if others else [])
        return [step]
    quals, rest_ = [], []
    for c in rest:
        q = _quality(c)
        (quals if q is not None else rest_).append(q if q is not None else c)
    noun = ", ".join(KIND_NOUN[k] for k in kinds[1])
    used.append("where kind = X -> the plural noun" + (" and its qualities" if quals else "")
                + (" (the rest a where)" if rest_ else ""))
    return [" ".join([noun, *quals])] + ([f"where {' and '.join(rest_)}"] if rest_ else [])


def migrate(old: str) -> Rewrite:
    """A saved query in today's words, in the new words; the rules that changed it, and what was left, and why."""
    steps = split(old)
    used: list[str] = []
    left: list[str] = []
    out = [steps[0]]
    rows = False                                   # past a converting step: a where there is on rows, unchanged
    for i, s in enumerate(steps[1:], 1):
        w = _word(s)
        after = steps[i + 1:]
        if not rows and w == "where":
            prev = out[-1].split(" ", 1)
            m = re.fullmatch(r"kind\s*=\s*([\w-]+)", s[len("where "):].strip())
            if m and len(prev) == 2 and prev[0] == m[1] and prev[0] in SINGULAR and len(out) > 1 \
                    and focused(prev[0], after):
                used.append("X V | where kind = X -> X V (its focus)")
                continue
            out += _rewrite_where(s, after, used, left)
            continue
        if not rows and s == "drop where internal":
            used.append("drop where internal -> drop internal")
            out.append("drop internal")
            continue
        if not rows and w == "drop" and s.startswith("drop where "):
            got = _rewrite_where(s[len("drop "):], after, [], [])
            if len(got) == 1 and not got[0].startswith(("where", "keep", "system")) and _word(got[0]) not in SINGULAR:
                used.append("drop where kind = X -> drop X")
                out.append(f"drop {got[0]}")
                continue
        if w == "loops" and not rows:
            nxt = after[0] if after else ""
            if _word(nxt) in SELECTING or nxt.startswith("as ") and nxt.split()[1] in DRAWINGS:
                prev = out[-1]
                if prev.startswith("keep "):
                    used.append("keep X | loops (before a drawing) -> loops through X")
                    out[-1] = f"loops through {prev[5:]}"
                else:
                    used.append("Q | loops (before a drawing) -> loops through (Q)")
                    out = [out[0], f"loops through ({join(out)})"]
                continue
            used.append("loops (a listing) -> feedback")
            out.append("feedback")
            rows = True
            continue
        if w == "as" and (got := _rewrite_bracket(s)) is not None:
            used.append("as K (options) -> data steps before as, the rest words after it")
            out += got
            continue
        if w in EXPAND:
            rows = True
        out.append(s)
    new = join(out)
    return Rewrite(old, new if used else old, used, left)


def rewrite(old: str) -> tuple[str, list[str]]:
    """A saved query in today's words, in the new words (its steps' whitespace folded); and the rules that changed
    it. (The corpus's form: ``migrate`` gives what was left too.)"""
    got = migrate(old)
    return (got.new if got.changed else join(split(old))), got.rules


def new_engine() -> bool:
    """Whether the installed engine speaks the model algebra: its parser says so with ``ALGEBRA`` (the doc's revision,
    4), set when it reads the new words with their new meanings (the singular's focus, ``feedback``). Until then a
    rewrite is neither suggested nor written: ``goal $goal | show e | as series`` parses today, but today it reads
    the whole loop, not the goal, so suggesting it early would change a page."""
    import importlib                                 # (the module: the package's own ``parse`` is the function)
    return bool(getattr(importlib.import_module("ergostat.modelquery.parse"), "ALGEBRA", None))


def readable(text: str) -> bool:
    """Whether the installed model query parser reads ``text``."""
    from .parse import QueryError, parse
    try:
        parse(text)
    except QueryError:
        return False
    return True


def suggested(text: str) -> Rewrite | None:
    """The rewrite ``check`` names in a note: a deprecated spelling, once the installed engine reads its new form."""
    got = migrate(text)
    return got if got.changed and new_engine() and readable(got.new) else None


# ---------------------------------------------------------------- where model queries are saved
def queries_in(o, path: tuple = ()):
    """Every model query in a loaded dashboard, design or template (a ``model:`` value with a pipe in it: a
    template's ``model: haiku`` is an AI model's name), with the keys that lead to it."""
    if isinstance(o, dict):
        for k, v in o.items():
            if k == "model" and isinstance(v, str) and "|" in v:
                yield path, v
            else:
                yield from queries_in(v, (*path, k))
    elif isinstance(o, list):
        for i, x in enumerate(o):
            yield from queries_in(x, (*path, i))


# ---------------------------------------------------------------- the files: shown, and on --write written
SHIPPED = ("ergostat/web/ui/src/lib/designs", "ergostat/web/presets.yaml", "ergostat/library/templates")


@dataclass
class Found:
    """One saved model query in one file, and its migration."""
    file: object                    # a Path
    line: int | None
    rewrite: Rewrite
    written: bool = False
    why_not: str = ""               # why it is not (to be) written: the engine, a comment, a value over lines


def shipped_files(root) -> list:
    """ergostat's own saved queries: the page designs, the presets and the templates."""
    from pathlib import Path
    out = []
    for w in SHIPPED:
        p = Path(root) / w
        out += [p] if p.is_file() else sorted(x for x in p.rglob("*") if x.suffix in (".json", ".yaml", ".yml"))
    return out


def _load(path, text: str) -> list:
    import json

    import yaml
    try:
        return [json.loads(text)] if str(path).endswith(".json") else list(yaml.safe_load_all(text))
    except Exception:                            # (a file that is not data: a template's own text)
        return []


def _forms(path, old: str, new: str) -> list[tuple[str, str]]:
    """How ``old`` may be written in the file, each with how ``new`` is written in its place: JSON's (and YAML's)
    double quotes, YAML's single quotes, and a plain YAML value (quoted in its place when the new words need it)."""
    import json
    dq = (json.dumps(old, ensure_ascii=False), json.dumps(new, ensure_ascii=False))
    if str(path).endswith(".json"):
        return [dq]
    sq = ("'" + old.replace("'", "''") + "'", "'" + new.replace("'", "''") + "'")
    plain_new = new if not re.search(r"[,#\[\]{}]|: ", new) or re.search(r"[,#\[\]{}]|: ", old) else dq[1]
    return [dq, sq, (old, plain_new)]


def plan(files, write: bool = False) -> list[Found]:
    """Each saved model query in ``files`` that the migration changes or leaves with a reason, with its line; with
    ``write``, each file written with its rewrites, checked by reading it back (a file that would not read back the
    rewrites is left as it was, and says so). A rewrite is written only once the installed engine speaks the new
    words (``new_engine``) and reads it."""
    from pathlib import Path
    out: list[Found] = []
    engine = new_engine()
    for f in files:
        f = Path(f)
        try:
            text = f.read_text(encoding="utf-8")
        except OSError:
            continue
        seen: dict[str, Rewrite] = {}
        for _, q in (x for d in _load(f, text) for x in queries_in(d)):
            if q not in seen:
                seen[q] = migrate(q)
        new_text, mine = text, []
        for q, rw in seen.items():
            if not rw.changed and not rw.left:
                continue
            form = next(((a, b) for a, b in _forms(f, q, rw.new) if a in text), None)
            line = text[:text.index(form[0])].count("\n") + 1 if form else None
            got = Found(f, line, rw)
            if not rw.changed:
                got.why_not = "left: " + "; ".join(x.split(": left: ", 1)[-1] for x in rw.left)
            elif form is None:
                got.why_not = "written over several lines in the file: rewrite it by hand"
            elif commented(q):
                got.why_not = "it has a comment the rewrite would drop: rewrite it by hand"
            elif not engine:
                got.why_not = "not written: this ergostat's engine does not speak the new words yet"
            elif not readable(rw.new):
                got.why_not = "not written: this ergostat's parser does not read the new words"
            else:
                new_text = new_text.replace(form[0], form[1])
                mine.append(got)
            out.append(got)
        if write and mine:
            applied = {x.rewrite.old for x in mine}
            want = {seen[q].new if q in applied else q for q in seen}
            back = {q for d in _load(f, new_text) for _, q in queries_in(d)}
            if back == want:
                f.write_text(new_text, encoding="utf-8")
                for x in mine:
                    x.written = True
            else:
                for x in mine:
                    x.why_not = "not written: the file would not read back as rewritten; rewrite it by hand"
    return out


def report(found: list[Found], write: bool, root=None) -> list[str]:
    """The lines ``ergostat check --migrate-queries`` prints: each change (file:line, the rules, before and after),
    each left, and the counts by rule."""
    from collections import Counter
    from pathlib import Path
    lines: list[str] = []

    def at(x: Found) -> str:
        p = Path(x.file)
        try:
            p = p.relative_to(root) if root else p
        except ValueError:
            pass
        return f"{p}:{x.line}" if x.line else str(p)
    changed = [x for x in found if x.rewrite.changed]
    left = [x for x in found if not x.rewrite.changed]
    for x in changed:
        lines += [f"{at(x)}  {'; '.join(x.rewrite.rules)}", f"  - {x.rewrite.old}", f"  + {x.rewrite.new}"]
        if x.why_not and not x.written:
            lines.append(f"    ({x.why_not})")
    for x in left:
        lines += [f"{at(x)}  {x.why_not}", f"  = {x.rewrite.old}"]
    by_rule = Counter(r for x in changed for r in x.rewrite.rules)
    files = {str(x.file) for x in changed}
    lines.append("")
    lines.append(f"{len(changed)} saved model quer{'y' if len(changed) == 1 else 'ies'} in {len(files)} "
                 f"file{'' if len(files) == 1 else 's'} take the new words; {len(left)} left as written"
                 + (f"; {sum(x.written for x in changed)} written" if write else " (a dry run: --write writes them)"))
    for r, n in by_rule.most_common():
        lines.append(f"  {n:4}  {r}")
    if changed and not new_engine():
        lines.append("this ergostat's engine does not speak the new words yet: nothing is written until it does")
    return lines


# ---------------------------------------------------------------- named panels (13.3, 16: panel: and title:)
# A panel in the old form (``panel: KIND``, ``title: T``) is written in the new (``name: T``, its kind inferred from its
# model query's ``as`` and left out, else ``kind: KIND``): docs/proposals/model-algebra.md 13 (D16). A panel with no
# title is left as it is: a name is its heading, so naming one is the owner's (a head panel drawn without one would
# gain a heading); ``panel:`` is still read for it.

@dataclass
class PanelRewrite:
    """One panel's migration: where it is (its keys' path), what changes, and why one is left."""
    path: tuple
    title: str | None
    old: dict
    new: dict | None                # None: left as it is (``why``)
    rules: list[str] = field(default_factory=list)
    why: str = ""
    query: tuple[str, str] | None = None    # its model query's text rewritten (as table -> as spans), old and new


def _as_word(text: str) -> tuple[int, int, str] | None:
    """Where the last ``as``'s word is in ``text`` (its start, end and the word), when it ends the query."""
    from .parse import QueryError, parse
    try:
        q = parse(text)
    except QueryError:
        return None
    last = q.steps[-1] if q.steps else None
    if last is None or last.name != "as" or last.args.get("fork"):
        return None
    m = re.search(r"([a-z-]+)\s*$", text[:last.at[1]])
    return (m.start(1), m.end(1), m.group(1)) if m else None


def panel_rewrite(x: dict, path: tuple = ()) -> PanelRewrite:
    """A panel's new form (13.3): ``title`` → ``name`` in its place; ``panel`` dropped where its model query's ``as``
    infers it, the ``as`` naming the kind where it draws that shape plainly (``as table`` drawn by Spans → ``as
    spans``), else ``panel`` → ``kind``."""
    from .analyse import panel_kind
    from .parse import PANELS
    kind = x.get("panel")
    got = PanelRewrite(path, x.get("title"), x, None)
    if x.get("title") in (None, "") and x.get("name") is None:
        got.why = "no title: give it a name: by hand (its heading), then its panel: can go"
        return got
    q = x.get("query")
    model = q.get("model") if isinstance(q, dict) and isinstance(q.get("model"), str) else None
    inferred = panel_kind(model) if model is not None else None
    new_query = None
    if model is not None and inferred != kind and kind in PANELS and (w := _as_word(model)) is not None \
            and w[2] == PANELS[kind]:
        new_query = model[:w[0]] + kind + model[w[1]:]
        got.query = (model, new_query)
        got.rules.append(f"as {w[2]} drawn by {kind}: as {kind} (13.3)")
        inferred = kind
    out: dict = {}
    for k, v in x.items():
        if k == "title":
            out["name"] = v
        elif k == "panel":
            if inferred == kind:
                continue
            out["kind"] = v
        elif k == "query" and new_query is not None:
            out["query"] = {**v, "model": new_query}
        else:
            out[k] = v
    if "title" in x:
        got.rules.append("title: is name: (13.1)")
    got.rules.append("panel: inferred from its as, left out (13.1)" if inferred == kind and kind is not None
                     else "panel: is kind: (13.1)")
    got.new = out
    return got


def panels_in(o, path: tuple = (), under: bool = False):
    """Every panel in the old form (a map with ``panel:``, not a row) in a loaded design or dashboard file, with the
    keys that lead to it."""
    if isinstance(o, dict):
        if under and "panel" in o and "row" not in o and o.get("panel") != "row":
            yield path, o
        for k, v in o.items():
            yield from panels_in(v, (*path, k), k == "panels" and isinstance(v, list))
    elif isinstance(o, list):
        for i, x in enumerate(o):
            yield from panels_in(x, (*path, i), under)


def _put(o, path: tuple, v):
    for k in path[:-1]:
        o = o[k]
    o[path[-1]] = v


def _yaml_edits(text: str, rws: list[PanelRewrite]) -> str | None:
    """The YAML text with each panel's keys renamed and its ``panel:`` taken out, in place (block or flow style), by
    the composed nodes' marks; None when one cannot be placed."""
    import yaml
    try:
        docs = list(yaml.compose_all(text, Loader=yaml.SafeLoader))
    except yaml.YAMLError:
        return None

    def node_at(n, path):
        for k in path:
            if isinstance(n, yaml.MappingNode):
                n = next((v for kk, v in n.value if kk.value == k), None)
            elif isinstance(n, yaml.SequenceNode) and isinstance(k, int) and k < len(n.value):
                n = n.value[k]
            else:
                return None
            if n is None:
                return None
        return n
    edits: list[tuple[int, int, str]] = []
    for rw in rws:
        n = node_at(docs[rw.path[0]] if docs else None, rw.path[1:]) if docs else None
        if not isinstance(n, yaml.MappingNode):
            return None
        pairs = n.value
        for i, (k, v) in enumerate(pairs):
            if k.value == "title":
                edits.append((k.start_mark.index, k.end_mark.index, "name"))
            elif k.value == "query" and rw.query is not None:
                mv = next((vv for kk, vv in v.value if kk.value == "model"), None) if isinstance(v, yaml.MappingNode) \
                    else None
                if mv is None:
                    return None
                raw = text[mv.start_mark.index:mv.end_mark.index]
                w = _as_word(rw.query[0])
                m = list(re.finditer(rf"\bas\s+{re.escape(w[2])}\b", raw))
                if not m:
                    return None
                at = mv.start_mark.index + m[-1].end() - len(w[2])
                edits.append((at, at + len(w[2]), rw.old["panel"]))
            elif k.value == "panel":
                if "kind" in rw.new:
                    edits.append((k.start_mark.index, k.end_mark.index, "kind"))
                    continue
                s, e = k.start_mark.index, v.end_mark.index
                if n.flow_style:
                    if i + 1 < len(pairs):
                        e = pairs[i + 1][0].start_mark.index
                    elif i > 0:
                        s = pairs[i - 1][1].end_mark.index
                    edits.append((s, e, ""))
                else:
                    ls = text.rfind("\n", 0, s) + 1
                    le = text.find("\n", e)
                    le = len(text) if le < 0 else le + 1
                    lead = text[ls:s]
                    if text[e:le].strip() or i + 1 >= len(pairs):
                        return None
                    if lead.strip() == "-":                    # (- panel: X: the next key takes the dash)
                        nk = pairs[i + 1][0].start_mark
                        nls = text.rfind("\n", 0, nk.index) + 1
                        if text[nls:nk.index].strip():
                            return None
                        edits.append((ls, le, ""))
                        edits.append((nls, nk.index, lead))
                    elif lead.strip():
                        return None
                    else:
                        edits.append((ls, le, ""))
    for s, e, new in sorted(edits, reverse=True):
        text = text[:s] + new + text[e:]
    return text


@dataclass
class PanelsFound:
    file: object
    rewrites: list[PanelRewrite]
    written: bool = False
    why_not: str = ""


def plan_panels(files, write: bool = False) -> list[PanelsFound]:
    """Each file's panels in the old form and their new (13.3); with ``write``, the file written, checked by reading it
    back (one that would not read back as rewritten is left as it was, and says so)."""
    import copy
    import json
    from pathlib import Path
    out = []
    for f in files:
        f = Path(f)
        if f.suffix not in (".json", ".yaml", ".yml"):
            continue
        try:
            text = f.read_text(encoding="utf-8")
        except OSError:
            continue
        docs = _load(f, text)
        rws = [panel_rewrite(x, (i, *p)) for i, d in enumerate(docs) for p, x in panels_in(d)]
        if not rws:
            continue
        got = PanelsFound(f, rws)
        out.append(got)
        doing = [r for r in rws if r.new is not None]
        if not write or not doing:
            continue
        want = copy.deepcopy(docs)
        for r in doing:
            _put(want[r.path[0]], r.path[1:], r.new)
        if f.suffix == ".json":
            new_text = json.dumps(want[0], indent=1, ensure_ascii=False) + ("\n" if text.endswith("\n") else "")
        else:
            new_text = _yaml_edits(text, doing)
        if new_text is not None and _load(f, new_text) == want:
            f.write_text(new_text, encoding="utf-8")
            got.written = True
        else:
            got.why_not = "not written: the file would not read back as rewritten; rewrite its panels by hand"
    return out


def report_panels(found: list[PanelsFound], write: bool, root=None) -> list[str]:
    """The lines ``ergostat check --migrate-queries`` prints for the panels: each file's counts, each left with why."""
    from collections import Counter
    from pathlib import Path
    lines: list[str] = []
    for x in found:
        p = Path(x.file)
        try:
            p = p.relative_to(root) if root else p
        except ValueError:
            pass
        done = [r for r in x.rewrites if r.new is not None]
        left = [r for r in x.rewrites if r.new is None]
        lines.append(f"{p}: {len(done)} panel{'' if len(done) == 1 else 's'} take name: (and kind: where their as cannot "
                     f"say it); {len(left)} left" + (" (written)" if x.written else f" ({x.why_not})" if x.why_not
                                                     else ""))
        for r in done:
            if r.query is not None:
                lines += [f"  {r.title}: {'; '.join(r.rules[:1])}", f"    - {r.query[0]}", f"    + {r.query[1]}"]
        for r in left:
            lines.append(f"  = {'/'.join(str(k) for k in r.path[1:])} ({r.old.get('panel')}): {r.why}")
    by = Counter(rule for x in found for r in x.rewrites if r.new is not None for rule in r.rules)
    if found:
        lines.append("")
        lines.append(f"{sum(1 for x in found for r in x.rewrites if r.new is not None)} panels take the new form; "
                     f"{sum(1 for x in found for r in x.rewrites if r.new is None)} left as written"
                     + ("" if write else " (a dry run: --write writes them)"))
        for r, n in by.most_common():
            lines.append(f"  {n:4}  {r}")
    return lines
