"""Answering a question with a page (the owner, 2026-11-30: "I wonder if we could just have AI make a dashboard to help
answer questions ... Just click 'regenerate' a bunch of times until I find one that is good"; and then: "I want
something that eventually converges on the dashboards that solve the problem without needing AI. Like our ladder").

It is a loop of the modelling template (``pages: ask``), not a feature beside it:

- **The work is questions**: each one asked (a "Draft with AI" question in the dashboard editor, an "Investigate with
  AI" on an Inbox entry or a goal) starts an item of the built-in materialization ``ergostat.question``
  (``ergostat.question.asked``: its words, where it was asked and its place). It is drafted (each answer and each
  regeneration, ``ergostat.question.drafted``: the rung that answered, its panels, its cost), then kept (the owner's
  Save, ``ergostat.question.kept``: at which level, with its panels) or dropped (left unsaved). The template's stocks
  (questions-open, pages-proposed) and flows (questions-asked, pages-drafted, pages-kept, pages-dropped) count them.
- **One role, "answer a question with a page"**: the valve ``pages-drafted``, which proposes a page and never writes the
  model (only the owner's Save does). Its blocks fill it down the ladder, the lowest rung that can answer first
  (``LADDER``); a block the model does not declare is passed over. Each answer is a recorded run of its block (with its
  session and cost on the AI rungs), and says its rung (invariant 4).
- **Held like any agent** (invariants 3, 6, 12): asked only, never on its own; the AI rungs bounded (``TURNS`` calls,
  ``SECONDS``, ``PER_CALL`` dollars a call, each counted against modelling's ``ai-daily``); no tools and no valve but
  its own: it reads only through queries ergostat runs on its read-only sources.

The AI rung plans first (the owner, 2026-11-30: "It would need to generate a lot of the plan for my user experience
itself"): its first answer is a short plan (the problem in ergostat's words; what the owner needs to know at a glance,
in order; a line per panel), recorded with the draft and shown above its panels; a regeneration is told the plan before
and makes a new one. It is given the page's place and words, and, only when the owner asks ("Start from this page"),
the page's panels as a starting point; a query the owner started from (the Query page's "Make a dashboard of this…") is
a hint.

Each panel an AI rung drafts is tested as the query drafter tests one: run, and kept only when it answers in a shape
its kind draws. When some fail, it is told which and why and gives the dashboard again; one that still fails after
``ROUNDS`` is dropped.

It works as the owner does on the Query page (docs/stories/12-building-a-dashboard-on-the-query-page.md; 12.8 of
docs/proposals/model-algebra.md): it explores the slice bare (a model query with no ``as`` is answered with its
sections, each a member written as a query), keeps one panel a question of its plan, and places them by the layout
rules. What it tried (``ergostat.question.tried``: each query, its shape and size, kept or dropped and why) and why
each panel is where it is (``ergostat.question.placed``: the question it answers, its place in the reading order, the
rule that put it there) are kept on its question's item, and given to the page, which shows them while the draft is
edited; neither is saved into the dashboard."""

from __future__ import annotations

import json
import re
import time
import uuid

from ..store import within
from . import drafter as qd

MATERIALIZATION = "ergostat.question"
DESIGNER = "page-designer"   # who asks unasked (pages: auto, query/pagedesigner.py): never the owner
LADDER = (("rule", "page-rule"), ("program", "page-finder"), ("narrow-ai", "page-adapter"), ("ai", "page-drafter"))
#                                    (rung, block), lowest rung first: the one role's blocks, as the template declares them
ALIKE, NEAR = 0.6, 0.25      # words shared (of all), for a kept page to answer as it is (program), or adapted (narrow AI)
KEPT_MOST = 20               # kept questions at one place read, the newest first
RUNG = qd.RUNG
TURNS = 14                   # calls in one draft, at most: room to look at the data before drafting
ROUNDS = 3                   # dashboards it may give: the first, then again with the failing panels fixed or left out
SECONDS = 600.0              # one draft's time, in all
PER_CALL = 1.00              # dollars one call may spend (its --max-budget-usd, and its reservation of ai-daily)
MOST, LEAST = 14, 5          # panels in a draft: a whole page (the owner: "I wanted a whole page, big page")
SIZES = ("s", "m", "l", "full")
LEVELS = ("item", "kind", "one", "every", "new")
WORDS = ("system", "item", "goal", "agent", "materialization", "session")   # the page's words a draft may take as $WORD
START_MOST = 24              # a page's panels given as a starting point, at most


class Refused(qd.Refused):
    pass


def question_of(text: str) -> str:
    """The question as asked: a pasted ``# ... !!make`` line's words, else the text without a leading ``#``."""
    got = qd.asked(text or "")
    if got is not None:
        return got[0]
    return re.sub(r"^\s*#+\s*", "", (text or "").strip()).strip()


def place_of(investigated: str, place: str) -> str:
    """Where a question was asked, as the ladder matches it: an Inbox entry's kind (``ergostat.inbox:change``), a goal
    (``ergostat.goal``), else the page's own words (``item:task``, ``dashboard:NAME``, ``new``)."""
    if investigated.startswith("ergostat.inbox/"):
        return "ergostat.inbox:" + investigated.split("/")[1]
    if investigated.startswith("ergostat.goal/"):
        return "ergostat.goal"
    return re.sub(r"[^\w.:/ -]", "", place or "")[:120]


def plan_of(x) -> dict | None:
    """A plan as the AI rung gives it (``{problem, glance: [...], panels: [...]}``), kept short; None when it says
    nothing."""
    if not isinstance(x, dict):
        return None

    def lines(v, most: int, n: int) -> list[str]:
        v = v if isinstance(v, list) else [v] if isinstance(v, str) else []
        return [str(t).strip()[:n] for t in v if isinstance(t, (str, int, float)) and str(t).strip()][:most]
    plan = {"problem": str(x.get("problem") or "").strip()[:600], "glance": lines(x.get("glance"), 5, 300),
            "panels": lines(x.get("panels"), MOST, 200)}
    return plan if plan["problem"] or plan["glance"] or plan["panels"] else None


def place_words(place: str) -> str:
    """A place as the brief says it."""
    kind, _, name = (place or "").partition(":")
    return {"new": "a new dashboard", "materialization": f"the list of the materialization `{name}`'s items",
            "item": f"one item's page, of the materialization `{name}`", "dashboard": f"the dashboard `{name}`",
            "page": f"the {name} page", "ergostat.inbox": f"an Inbox entry ({name})", "ergostat.goal": "a goal's page"
            }.get(kind, f"`{place}`") if place else ""


GUIDE = "page-design.md"        # the design guide (the owner, 2026-11-30: "The drafter should probably have a lot of
#                                information about how to do good design, right?"): whole in the drafter's brief, its
#                                "In short" in the adapter's, its "The checklist" the drafter's self-check


def guide(part: str | None = None) -> str:
    """The design guide whole (headed as a section of a brief), or one of its ``## `` sections' body."""
    text = (qd.TEMPLATE / GUIDE).read_text(encoding="utf-8")
    if part is None:
        return re.sub(r"\A# (.*)", r"## The design guide: \1", text, count=1).strip()
    i = text.index(f"\n## {part}\n") + len(f"\n## {part}\n")
    j = text.find("\n## ", i)
    return text[i:j if j >= 0 else None].strip()


def _brief(spec, question: str, system: str, bind: dict, about: str, block: str = "page-drafter",
           file: str = "page-drafter.md", place: str = "", start: list | None = None, hint: dict | None = None,
           before: dict | None = None) -> str:
    text = qd.brief_of(spec, block, file)
    src = qd.brief_of(spec, qd.AGENT, "query-drafter.md")
    sources = src[src.index("## The four sources"):src.index("## The kinds of panel")].strip()
    text = text.replace("SOURCES", sources, 1).replace("KINDS", qd._kinds_words(), 1).replace("MODEL", qd.model_words(spec), 1)
    text = text.replace("DESIGN_GUIDE", guide(), 1).replace("DESIGN_SHORT", guide("In short"), 1)
    from .. import helpdocs
    text = text.rstrip() + "\n\n" + helpdocs.questions_text() + "\n"      # the owner's stories' questions (docs/stories)
    words = {k: v for k, v in bind.items() if k != "system"}
    return (f"{text}\n## What the owner asked\n\n> {question}\n\n"
            + (f"The page's system is `{system}` (`$system` in a model query, `:system` in SQL).\n" if system
               else "The page has no system: start a model query from `all` or a system's name.\n")
            + "".join(f"The page's `${k}` is `{v}` (`:{k}` in SQL): write `${k}`, never its value.\n" for k, v in words.items())
            + (f"It is asked on {place_words(place)}.\n" if place else "")
            + (f"\n## What it is about\n\n{about}\n" if about else "")
            + ("\n## The page as it is now: start from it\n\nThe owner asked you to start from this page's panels "
               "(each its title, query and kind, as saved). Keep those that answer the question, change or replace the "
               "rest, and give the whole page, in the order it should be read:\n\n"
               + "\n".join(json.dumps(x, ensure_ascii=False) for x in start) + "\n" if start else "")
            + (f"\n## A query the owner started from\n\nIn {hint['source']}:\n\n    {hint['query']}\n\nIt is a hint: "
               "use it, rework it or answer the question another way.\n" if hint else "")
            + ("\n## The plan drafted before\n\nThe owner asked again (Regenerate): the last draft planned this. Make a "
               "new plan, another way to answer the question, not the same panels again:\n\n"
               + json.dumps(before, ensure_ascii=False) + "\n" if before else ""))


def _rows(r: dict, most: int = 3) -> str:
    """An answer's first rows as `column: value` lines, for the brief."""
    if r.get("error") or not isinstance(r.get("rows"), list):
        return ""
    names = [str(c.get("name")) for c in r.get("columns") or []]
    out = []
    for row in r["rows"][:most]:
        vals = row if isinstance(row, list) else [row]
        out.append("; ".join(f"{n}: {qd._cell(v)}" for n, v in zip(names, vals) if v not in (None, "", [], {})))
    return "\n".join(f"- {x}" for x in out if x)


def investigation(live, p, item: str, bind: dict, system: str, window: float) -> tuple[str, str]:
    """The question an Inbox entry (``ergostat.inbox/...``) or a goal (``ergostat.goal/NAME``) asks, and what the drafter
    is told about it: its card, why it was raised, its root, and the parts and items it names."""
    params = {**bind, "item": item}
    ask = lambda q: qd.run_query(live, p, "model", q, system, window, params)       # noqa: E731
    if item.startswith("ergostat.goal/"):
        goal = item.split("/", 1)[1]
        params["goal"] = goal
        about = [("The goal", _rows(ask("all | goal $goal | where kind = goal | show name, state, keeps, value, how far, "
                                          "stuck at, why, root, who acts, how | as table")))]
        question = f"Why is the goal {goal} not met, and what would get its loop moving?"
    else:
        card = ask("all | item $item | items | show title, state, asked, subject | as table")
        entry = ask("all | inbox | where id = $item | as table")
        title = next((str(v) for n, v in zip([c.get("name") for c in card.get("columns") or []],
                                             (card.get("rows") or [[None]])[0]) if n == "title" and v), "") \
            if isinstance(card.get("rows"), list) and card.get("rows") else ""
        about = [("The entry", _rows(card)), ("Its card in the Inbox", _rows(entry, 1)),
                 ("The goal it is about", _rows(ask("all | about $item | where kind = goal | show name, state, keeps, value, "
                                                    "stuck at, why, root, who acts, how | as table"))),
                 ("The parts it names", _rows(ask("all | about $item | show kind, name | as table"), 12))]
        question = (f"Why was I asked “{title}”, and what should I do?" if title
                    else f"Why was I asked about {item}, and what should I do?")
    words = "\n\n".join(f"{h}:\n{t}" for h, t in about if t)
    return question, (f"It is `{item}` (the page's `$item`).\n\n{words}" if words else f"It is `{item}` (the page's `$item`).")


def check_panel(live, p, x, system: str, window: float, bind: dict, rows: dict | None = None,
                answers: dict | None = None) -> tuple[dict | None, str]:
    """One drafted panel run and checked: the panel as it is saved (``{panel, title, query, draw, size ...}``) and its
    answer in a line, or None and why it does not pass. ``rows``, when given, gets its answer's first rows under its
    title (the self-check is shown them); ``answers``, its answer under its title (what was tried, story 12)."""
    from ..spec.dashboards import DRAW, templates_problem
    if not isinstance(x, dict):
        return None, "a panel is an object: title, source, query, kind, draw, size"
    src, q, kind = str(x.get("source") or ""), str(x.get("query") or "").strip(), str(x.get("kind") or "")
    title = str(x.get("title") or "").strip()[:120]
    if not title:
        return None, "it has no title: say what it answers"
    if kind not in qd.KINDS and not (kind == "diagram" and src == "model"):
        return None, f"{kind!r} is not a kind it may choose ({', '.join(qd.KINDS)}, or diagram for a model query)"
    res = qd.run_query(live, p, src, q, system, window, bind)
    if answers is not None:
        answers[title] = res
    no = qd.draws(kind, res) if kind != "diagram" else None if res.get("shape") in DIAGRAMS and not res.get("error") \
        else (f"it answered an error: {res['error']}" if res.get("error") else
              "a diagram draws a model query that ends as dynamics, as control or as process")
    if no is not None:
        return None, no
    if rows is not None:
        rows[title] = _rows(res) or "(no rows)"
    draw = {k: v for k, v in (x.get("draw") or {}).items() if k in DRAW.get(kind, {})} if isinstance(x.get("draw"), dict) else {}
    query = {"source": "events", "text": q} if src == "events" and kind != "log" else {src: q}
    if src == "events" and kind == "log" and system:
        query["system"] = "$system"
    panel = {"panel": kind, "title": title, "size": x.get("size") if x.get("size") in SIZES else "m", "query": query}
    if draw:
        panel["draw"] = draw
    if isinstance(x.get("note"), str) and x["note"].strip():
        panel["note"] = x["note"].strip()[:200]
    says = x.get("says")
    if isinstance(says, str):
        says = [says]
    if isinstance(says, list) and says and all(isinstance(t, str) for t in says) and templates_problem(says) is None:
        panel["says"] = says
    return panel, qd.shown(res).splitlines()[0]


def as_asked(panel: dict) -> dict | None:
    """A saved panel as a drafter writes one (``{title, source, query, kind, draw, size, note, says}``), so a kept page
    is checked, and shown to the adapter, the same way; None for one of several queries or a preset."""
    from ..spec.dashboards import kind_of as _kind_of, name_of as _name_of
    q = panel.get("query")
    if not isinstance(q, dict):
        return None
    if q.get("source") == "events":
        src, text = "events", q.get("text")
    else:
        got = [(s, q[s]) for s in qd.SOURCES if isinstance(q.get(s), str)]
        if len(got) != 1:
            return None
        src, text = got[0]
    return {k: v for k, v in {"title": _name_of(panel), "source": src, "query": text, "kind": _kind_of(panel),
                              "draw": panel.get("draw"), "size": panel.get("size"), "note": panel.get("note"),
                              "says": panel.get("says")}.items() if v not in (None, "", {}, [])}


def _said(text: str) -> dict | None:
    """The one JSON line of an answer (``try``, ``dashboard`` or ``cannot``), the last that reads as one."""
    for raw in reversed((text or "").splitlines()):
        raw = raw.strip().strip("`").strip()
        if not raw.startswith("{"):
            continue
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if isinstance(d, dict) and (isinstance(d.get("try"), dict) or isinstance(d.get("dashboard"), dict)
                                    or isinstance(d.get("plan"), dict) or d.get("cannot") or "confirmed" in d):
            return d
    return None


# ---- what it tried and why each panel is where it is (docs/stories/12-building-a-dashboard-on-the-query-page.md, G6)

DIAGRAMS = ("dynamics", "control", "process")   # the shapes the Diagram draws (invariant 9: a page's drawings first)
TRIED_MOST = 40              # queries kept as tried in one draft, at most
FIRST_SCREEN = 650           # px of panels on the first screen at 1280x900, under the page's head (page-design.md, *Above the fold*)
HEIGHTS = {"diagram": 432, "stat": 192, "document": 240}   # px a panel is tall, by its kind (styles/panels.css), else
PANEL_H = 288                # the grid's usual height; `tall` half as tall again
GAP_Y = 24
SPANS = {"s": 4, "m": 6, "l": 8, "full": 12}
ORDINALS = ("1st", "2nd", "3rd")


def bare(text: str) -> bool:
    """Whether a model query is a bare slice (no ``as`` at its end: 12, D8), which the Query page draws whole."""
    plain = re.sub(r"'[^']*'|\"[^\"]*\"", "''", text or "")
    plain = re.sub(r"#[^\n]*", "", plain).strip()
    return bool(plain) and re.search(r"\|\s*as\b[^|]*$", plain) is None


def explored(live, p, text: str, system: str, window: float, bind: dict) -> dict:
    """A bare slice asked as the Query page draws it (story 11; modelquery/answer.py slice_view): its sections, each a
    member's query, its shape and its size; or its error."""
    from ..modelquery import QueryError
    from ..modelquery.answer import answer as model_answer
    values = {k: str(v) for k, v in {**bind, "system": system or bind.get("system")}.items() if v}
    until = time.time()
    try:
        return model_answer(live, p, text, values, until - max(60.0, window), until, 60, time.monotonic() + 30, bare=True)
    except QueryError as e:
        return {"error": f"model: {e.reason}"}
    except Exception as e:                           # one query's failure is told to it, never the draft's end
        return {"error": f"could not be answered ({type(e).__name__}: {e})"}


def sized(r: dict) -> tuple[str, str]:
    """An answer's shape and its size in words (``("table", "3 rows")``), as Tried lists them."""
    if r.get("error"):
        return "error", ""
    shape = str(r.get("shape") or ("series" if isinstance(r.get("series"), list) else "?"))
    n = lambda k, one, many: f"{len(r.get(k) or [])} {one if len(r.get(k) or []) == 1 else many}"   # noqa: E731
    if shape == "slice":
        return shape, n("sections", "section", "sections")
    if shape in DIAGRAMS:
        k = r["parts"] if isinstance(r.get("parts"), int) else len(r.get("nodes") or [])
        return shape, f"{k} {'part' if k == 1 else 'parts'}"
    if shape == "log" or isinstance(r.get("events"), list):
        return shape, n("events", "event", "events")
    if isinstance(r.get("rows"), list):
        return shape, n("rows", "row", "rows")
    if isinstance(r.get("series"), list):
        return shape, n("series", "series", "series") if r.get("series") else "none"
    if isinstance(r.get("nodes"), list):
        return shape, n("nodes", "part", "parts")
    return shape, ""


def slice_shown(r: dict) -> str:
    """A bare slice as the drafter is told it: its sections, each the query that draws it and its size."""
    lines = []
    for x in r.get("sections") or []:
        shape, size = sized(x)
        lines.append(f"  {x.get('section')}: {shape}{', ' + size if size else ''}: {x.get('query')!s}".replace("\n", " "))
    return (f"shape slice, {len(r.get('sections') or [])} sections (each a member you may keep as a panel, its query "
            "as written):\n" + "\n".join(lines)) if lines else "shape slice, no section has data"


def tried_of(tries: list, panels: list, failed: list, given: dict) -> list[dict]:
    """Each query tried (``tries``: ``{source, query, answer}``, in order, once each), kept or dropped and why: kept when a
    panel kept has it (the question it answers), dropped when its answer was an error or empty, failed its kind's
    check, or no panel kept it."""
    by_query = {}
    for n, x in enumerate(panels, 1):
        for q in _queries([x]):
            by_query.setdefault(q, (n, x))
    why_failed = {f["title"]: f["why"] for f in failed}
    out, seen = [], set()
    for t in tries:
        key = (t["source"], t["query"])
        if key in seen:
            continue
        seen.add(key)
        r = t.get("answer") or {}
        shape, size = sized(r)
        got = by_query.get(t["query"])
        if got:
            n, x = got
            ans = (given.get(x.get("title")) or {}).get("answers")
            kept, why = True, f"panel {n}" + (f": question {ans}" if isinstance(ans, int) else f": {ans}" if ans else "")
        elif r.get("error"):
            kept, why = False, f"an error: {str(r['error'])[:160]}"
        elif shape == "slice":
            kept, why = False, "explored: its sections are the members to choose from"
        elif t.get("title") in why_failed:
            kept, why = False, why_failed[t["title"]][:200]
        elif size in ("0 rows", "0 events", "none", "0 parts"):
            kept, why = False, "empty: nothing to draw yet"
        else:
            kept, why = False, "not on the page"
        out.append({"source": t["source"], "query": t["query"][:2000], "shape": shape, "size": size, "kept": kept,
                    "why": why})
        if len(out) >= TRIED_MOST:
            break
    return out


def _height(x: dict) -> int:
    kind = str(x.get("panel") or x.get("kind") or "")
    h = HEIGHTS.get(kind, PANEL_H)
    return int(h * 1.5) if x.get("tall") else h


def first_screen(panels: list) -> list[bool]:
    """Whether each panel lies whole on the first screen at 1280x900 (``FIRST_SCREEN``), laid out as the grid lays them:
    twelve columns, each row as tall as its tallest panel."""
    out, y, used, row_h = [], 0, 0, 0
    for x in panels:
        span = SPANS.get(str(x.get("size") or "m"), 6)
        if used + span > 12:
            y, used, row_h = y + row_h + GAP_Y, 0, 0
        h = _height(x)
        out.append(y + h <= FIRST_SCREEN)
        used, row_h = used + span, max(row_h, h)
    return out


def _rule_of(n: int, x: dict, panels: list, first: bool) -> str:
    """The layout rule that puts panel ``n`` where it is (docs/layout-rules.md; page-design.md *Above the fold*, *The
    order of a page*), when the drafter gave none."""
    kind = str(x.get("panel") or "")
    prev = panels[n - 2] if n > 1 else None
    if n == 1:
        return "the answer above the fold" + (": a diagram first" if kind == "diagram" else "")
    if prev is not None and str(prev.get("panel")) == "diagram" and kind in ("table", "log") \
            and SPANS.get(str(prev.get("size") or "m"), 6) + SPANS.get(str(x.get("size") or "m"), 6) <= 12:
        return "beside the drawing it explains: a table"
    if kind == "stat":
        return "a number to read at a glance, beside the answer" if first else "a number, after what it summarises"
    if str(x.get("size")) == "full" and not first:
        return "the detail: full width, after the answer and its evidence"
    return ("on the first screen, " if first else "below the fold, ") + "in the plan's reading order"


def placements(panels: list, plan: dict | None, given: dict | None = None) -> list[dict]:
    """Why each panel is where it is: ``{panel, order, answers, glance, rule, said, first}``: the question it answers (the
    drafter's ``answers``, a number of its plan's glance or words, else the glance line of its place), its place in the
    reading order, and the rule that put it there (the drafter's ``why``, else the layout rule it follows), said in
    one line ("1st, the answer above the fold: a diagram first")."""
    glance = list((plan or {}).get("glance") or [])
    shown = first_screen(panels)
    out = []
    for n, x in enumerate(panels, 1):
        g = (given or {}).get(x.get("title")) or {}
        ans = g.get("answers")
        if isinstance(ans, int) and 1 <= ans <= len(glance):
            question, number = glance[ans - 1], ans
        elif isinstance(ans, str) and ans.strip():
            question, number = ans.strip()[:200], None
        else:
            question, number = (glance[n - 1], n) if n <= len(glance) else ("", None)
        rule = str(g.get("why") or "").strip()[:200] or _rule_of(n, x, panels, shown[n - 1])
        order = ORDINALS[n - 1] if n <= len(ORDINALS) else f"{n}th"
        out.append({"panel": str(x.get("title") or ""), "order": n, "answers": question, "glance": number, "rule": rule,
                    "said": f"{order}, {rule}", "first": shown[n - 1]})
    return out


# ---- the record: each run of a block, and the question's events

def _started(p, block: str, rung: str, model: str | None, question: str, by: str) -> str:
    return p.events.add("agent.started", item=block, source="ergostat", data={
        "trigger": "asked", "by": by, "kind": "ai" if rung in ("ai", "narrow-ai") else "program", "rung": qd.RUNGS[rung],
        **({"model": model} if model else {}), "asked": question})["id"]


def _ended(p, block: str, run: str, ok: bool, began: float, why: str | None, ai: dict | None = None) -> None:
    p.events.add("agent.ran" if ok else "agent.failed", item=block, source="ergostat", causedby=run, data={
        "exit": 0 if ok else 1, "seconds": round(time.monotonic() - began, 3), "note": None if ok else (why or "")[:300],
        **({"ai": ai} if ai else {})})


def asked(p, question: str, where: str, place: str, investigated: str, by: str, suggested: str | None = None) -> str:
    """A question asked: a new ``ergostat.question`` item; its id."""
    qid = f"{MATERIALIZATION}/{uuid.uuid4().hex[:12]}"
    p.events.add(f"{MATERIALIZATION}.asked", item=qid, source="ergostat", data={
        "question": question, "where": where[:300] or None, "place": place or None, "investigated": investigated or None,
        "by": by, "asked_by": by, **({"suggested": suggested} if suggested else {})})
    return qid


# ---- the AI rungs: a conversation that ends in a dashboard, its panels each tested

def converse(live, p, spec, block: str, brief: str, question: str, system: str, bind: dict, window: float, by: str,
             model: str, daily: float | None, rung: str = "ai", turns_most: int = TURNS, rounds_most: int = ROUNDS,
             clock=time.monotonic, check: bool = False) -> dict:
    """One AI block's answer: its run and session recorded, each call within ai-daily. ``{ok, title, plan, panels,
    dropped, why, session, turns, cost_usd, checked}``: ``plan`` its plan (its first answer, or one given with the
    dashboard); ``checked`` (with ``check``: the drafter's) its self-check against the design guide's checklist, one
    more turn once a dashboard passes: ``{revised, words}``, or None when it had no turn left for it."""
    from ..numbers import modeller, modeller_spend
    start = clock()
    run = _started(p, block, rung, model, question, by)
    with within(run):                                # (every event it writes: caused by its run)
        kept = qd.Kept(p, run, model, block)
        kept.started(question)
        convo = [("ergostat", brief)]
        kept.line("user", brief)
        usd, tokens, turns, rounds = 0.0, 0, 0, 0
        title, panels, dropped, why, plan, checked = "", [], [], "it gave no dashboard", None, None
        seen: dict = {}                                  # each passing panel's first rows, by its title
        tries: list = []                                 # each query it tried, in order (G6): {source, query, answer, title?}
        given_by: dict = {}                              # what it said of each panel: {answers, why}, by its title

        def call() -> tuple[str | None, str | None]:
            """One call: its answer's text, or None and why it stopped."""
            nonlocal usd, tokens, turns
            left = SECONDS - (clock() - start)
            if left < 5:
                return None, f"its time ran out ({SECONDS:g} s)"
            prompt = "\n\n".join(f"### {who}\n\n{t}" for who, t in convo) + "\n\n### you\n"
            box: list = []
            try:
                held = modeller_spend.held(p, PER_CALL, daily, by=block, keep=False) if daily is not None else None
                if held is not None:
                    with held as box:
                        r = modeller.call(prompt, model, timeout=left, budget=PER_CALL)
                        box.append({"usd": r.get("usd")})
                else:
                    r = modeller.call(prompt, model, timeout=left, budget=PER_CALL)
            except modeller_spend.Capped as e:
                return None, f"no AI call: {e}"
            turns += 1
            usd += float(r.get("usd") or 0.0)
            tokens += int(r.get("tokens_in") or 0) + int(r.get("tokens_out") or 0)
            if r.get("error"):
                kept.line("user", f"(the call failed: {r['error']})")
                return None, f"the AI call failed: {r['error']}"
            text = str(r.get("result") or "")
            kept.line("assistant", text or "(nothing)", {"input_tokens": int(r.get("tokens_in") or 0),
                                                          "output_tokens": int(r.get("tokens_out") or 0)})
            convo.append(("you", text))
            return text, None

        def tested(given: list) -> tuple[list, list, list]:
            """Each panel given run and checked: those that pass, those that fail (with why), and a line each."""
            passed, failed, said = [], [], []
            for n, y in enumerate(given, 1):
                ran: dict = {}
                got, line = check_panel(live, p, y, system, window, bind, seen, ran)
                name = (y.get("title") if isinstance(y, dict) else None) or f"panel {n}"
                if isinstance(y, dict):
                    t = str(y.get("title") or "").strip()[:120]
                    if isinstance(y.get("query"), str) and y["query"].strip():
                        tries.append({"source": str(y.get("source") or ""), "query": y["query"].strip(), "title": t,
                                      "answer": ran.get(t) or {}})
                    given_by[t] = {k: y[k] for k in ("answers", "why") if y.get(k) not in (None, "")}
                if got is None:
                    failed.append({"title": str(name)[:120], "why": line})
                    said.append(f"{n}. {name}: does not pass: {line}")
                else:
                    passed.append(got)
                    said.append(f"{n}. {name}: passes ({line})")
            return passed, failed, said

        try:
            done = False
            while turns < turns_most:
                text, stop = call()
                if text is None:
                    why = stop or why
                    break
                d = _said(text)
                if d is None:
                    reply = "That was not one JSON line of plan, try, dashboard or cannot. Answer with exactly one."
                elif d.get("cannot"):
                    why = f"it says it cannot: {str(d['cannot'])[:300]}"
                    break
                elif isinstance(d.get("plan"), dict):
                    plan = plan_of(d["plan"]) or plan
                    reply = ("Your plan is noted. Now look only at what you must (try), then give the dashboard it plans, "
                             "its panels in the plan's order." if plan else "That plan says nothing: give problem, glance "
                             "and panels.")
                elif isinstance(d.get("try"), dict):
                    t = d["try"]
                    src, q = str(t.get("source")), str(t.get("query") or "")
                    if src == "model" and bare(q):           # a bare slice: its sections, the members to choose from
                        res = explored(live, p, q, system, window, bind)
                        reply = "ergostat ran it: " + (slice_shown(res) if res.get("shape") == "slice" else qd.shown(res))
                    else:
                        res = qd.run_query(live, p, src, q, system, window, bind)
                        reply = "ergostat ran it: " + qd.shown(res)
                    if q.strip():
                        tries.append({"source": src, "query": q.strip(), "answer": res})
                elif not isinstance(d.get("dashboard"), dict):
                    reply = "There is no dashboard to confirm yet: give one."
                else:
                    rounds += 1
                    x = d["dashboard"]
                    plan = plan or plan_of(x.get("plan"))
                    given = list(x.get("panels") or [])[:MOST] if isinstance(x.get("panels"), list) else []
                    title = str(x.get("title") or "").strip()[:120]
                    passed, failed, said = tested(given)
                    panels, dropped = passed, failed
                    if not given:
                        why = "its dashboard had no panels"
                        reply = "That dashboard has no panels. Give two to eight."
                    elif not failed or rounds >= rounds_most:
                        if passed:
                            kept.line("user", "ergostat ran every panel:\n" + "\n".join(said)
                                      + (f"\nKept {len(passed)}; {len(failed)} dropped." if failed else "\nAll kept."))
                            done = True
                            break
                        why = f"no panel of its {rounds} dashboards passed; the last: {failed[-1]['why']}"
                        kept.line("user", "ergostat ran every panel:\n" + "\n".join(said))
                        break
                    else:
                        reply = ("ergostat ran every panel:\n" + "\n".join(said)
                                 + "\nGive the whole dashboard again, those that do not pass fixed or left out.")
                kept.line("user", reply)
                convo.append(("ergostat", reply))
            else:
                if not panels:
                    why = f"no dashboard passed in {turns_most} turns ({why})"
            if done and check and turns < turns_most:   # the self-check: one more turn, against the guide's checklist
                ask = self_check(panels, seen)
                kept.line("user", ask)
                convo.append(("ergostat", ask))
                text, _ = call()
                d = _said(text) if text is not None else None
                x = d.get("dashboard") if isinstance(d, dict) else None
                if isinstance(x, dict) and isinstance(x.get("panels"), list) and x["panels"]:
                    passed, failed, said = tested(list(x["panels"])[:MOST])
                    if passed:
                        n = revised(panels, passed)
                        panels, title = passed, str(x.get("title") or "").strip()[:120] or title
                        dropped = failed                      # (the revision is the whole page again)
                        plan = plan_of(x.get("plan")) or plan
                        checked = {"revised": n, "words": checked_words(n)}
                        kept.line("user", "ergostat ran every panel of the revision:\n" + "\n".join(said)
                                  + f"\nIt replaces the draft ({checked['words']}).")
                    else:
                        checked = {"revised": 0, "words": "checked against the design guide; its revision did not pass, "
                                                           "so the draft stands"}
                        kept.line("user", "No panel of the revision passed: the draft stands.")
                elif text is not None:
                    checked = {"revised": 0, "words": checked_words(0)}
                    if not (isinstance(d, dict) and "confirmed" in d):
                        kept.line("user", "(neither a confirmation nor a revision: the draft stands)")
        except Exception as e:                           # recorded as failed, never left open
            why = f"{type(e).__name__}: {e}"
            panels = []
        ok = bool(panels)
        kept.ended(ok, usd, turns, json.dumps({"title": title, "panels": [x["title"] for x in panels]}) if ok else why)
        _ended(p, block, run, ok, start, why, {"cost_usd": round(usd, 6), "cost": "reported", "model": model, "turns": turns,
                                               "tokens": {"total": tokens}, "items": [kept.item]})
        return {"ok": ok, "title": title, "plan": plan, "panels": panels, "dropped": dropped, "why": None if ok else why,
                "session": kept.item, "turns": turns, "cost_usd": round(usd, 6), "model": model, "run": run,
                "checked": checked if ok else None, "tried": tried_of(tries, panels if ok else [], dropped, given_by),
                "placed": placements(panels, plan, given_by) if ok else []}


def self_check(panels: list, seen: dict) -> str:
    """The self-check's turn: the design guide's checklist, and the dashboard that passed with each panel's first rows."""
    shown = []
    for n, x in enumerate(panels, 1):
        asked_as = as_asked(x) or {"title": x.get("title")}
        rows = str(seen.get(x.get("title")) or "(not shown)")
        shown.append(f"{n}. {json.dumps(asked_as, ensure_ascii=False)}\n   its first rows:\n"
                     + "\n".join("   " + r for r in rows.splitlines()))
    return ("Every panel passes. Before it is shown to the owner, check the page against the design guide's checklist:"
            "\n\n" + guide("The checklist") + "\n\nThe page, in its order, each panel with its first rows:\n\n"
            + "\n".join(shown)
            + '\n\nIf it passes, answer {"confirmed": "one line: why"}. If not, give the whole dashboard again, revised '
              "(the same form as before): it is run and checked again, and replaces the draft.")


def revised(before: list, after: list) -> int:
    """How many panels a revision changed: those new or changed (a renamed one once), and those taken out."""
    old = [json.dumps(x, sort_keys=True) for x in before]
    return sum(1 for x in after if json.dumps(x, sort_keys=True) not in old) + max(0, len(before) - len(after))


def checked_words(n: int) -> str:
    """What the page says of the self-check."""
    return "checked against the design guide; " + ("it stands as drafted" if n == 0
                                                     else f"revised {n} panel{'' if n == 1 else 's'}")


def _ai(live, p, spec, a: dict) -> dict | None:
    """The AI rung: the page drafter drafts a whole dashboard."""
    model, daily = qd.ai_of(spec, "page-drafter")
    brief = _brief(spec, a["question"], a["system"], a["bind"], a["about"], place=a["place"], start=a.get("start"),
                   hint=a.get("hint"), before=a.get("before"))
    return converse(live, p, spec, "page-drafter", brief, a["question"], a["system"], a["bind"], a["window"], a["by"],
                    model, daily, check=True)


# ---- the rungs below AI: the pages the owner kept before, read as the materialization folds them (never a scan)

QUIET = {"a", "an", "the", "of", "to", "is", "are", "was", "were", "be", "and", "or", "what", "which", "how", "why",
         "who", "i", "my", "me", "we", "our", "do", "does", "did", "for", "in", "on", "at", "it", "its", "this", "that",
         "should", "about", "with", "from", "by", "so", "now", "there", "any", "all", "show", "me"}


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9][a-z0-9._-]*", (text or "").lower()) if w not in QUIET}


def alike(a: str, b: str) -> float:
    """How alike two questions' words are: those shared, of all of them (0 to 1)."""
    x, y = words(a), words(b)
    return len(x & y) / len(x | y) if x and y else 0.0


def kept_at(live, p, a: dict) -> list[dict]:
    """The questions kept at ``a``'s place, the newest first (``KEPT_MOST``), each with how alike it is to this one:
    ``{of, question, level, panels, investigated, alike}``. Read through the item views by the place's field (one
    indexed lookup), then each one's own events by its id."""
    if not a["place"]:
        return []
    r = qd.run_query(live, p, "sql", "select f.id from item_fields f join item_list l on l.id = f.id "
                     "where f.materialization = 'ergostat.question' and f.field = 'place' and f.value = :q "
                     f"and l.state = 'kept' order by l.last desc limit {KEPT_MOST}", "", a["window"], {"q": a["place"]})
    out = []
    for row in r.get("rows") or []:
        of = row[0] if isinstance(row, list) else row
        if of == a["of"]:
            continue
        evs = p.events.query(n=None, item=of, type=f"{MATERIALIZATION}.asked,{MATERIALIZATION}.kept")
        ask = next((e["data"] for e in evs if e["type"].endswith(".asked")), {})
        kept = next((e["data"] for e in reversed(evs) if e["type"].endswith(".kept")), None)
        if not kept or not isinstance(kept.get("kept"), list) or not kept["kept"]:
            continue
        same = 1.0 if a["investigated"] and ask.get("investigated") and not a.get("own") else alike(a["question"], str(ask.get("question") or ""))
        out.append({"of": of, "question": str(ask.get("question") or ""), "level": kept.get("level"), "panels": kept["kept"],
                    "by": ask.get("asked_by") or ask.get("by"),
                    "investigated": ask.get("investigated"), "alike": round(same, 3)})
    return sorted(out, key=lambda x: -x["alike"])


def _model_text(p) -> str:
    """The model's YAML as written (its files), to tell a kept page still saved there from one since taken out."""
    from pathlib import Path
    d = Path(p.model.path).parent
    return "".join(f.read_text(encoding="utf-8", errors="replace") for f in sorted(d.glob("*.yaml"))[:50])


def _queries(panels: list) -> list[str]:
    out = []
    for x in panels:
        q = x.get("query") if isinstance(x, dict) else None
        out += [str(v) for k, v in (q.items() if isinstance(q, dict) else []) if k in (*qd.SOURCES, "text") and isinstance(v, str)]
    return out


def _rule(live, p, spec, a: dict) -> dict | None:
    """The rule rung: a page kept for an alike question at this place, saved where it applies here (for every such page,
    or for this item), and still in the model: it is drawn here already, with no AI and nothing new."""
    began = time.monotonic()
    found = [k for k in kept_at(live, p, a) if k["alike"] >= ALIKE and (k["level"] in ("kind", "one", "every") or (
        k["level"] == "item" and k["investigated"] and k["investigated"] == a["investigated"]))]
    if not found:
        return None
    text = _model_text(p)
    k = next((k for k in found if _queries(k["panels"]) and all(q in text for q in _queries(k["panels"]))), None)
    if k is None:
        return None
    run = _started(p, "page-rule", "rule", None, a["question"], a["by"])
    where = {"one": "for every such page", "every": "for every such page in the project", "item": "for this item",
             "kind": "for every entry of its kind"}[k["level"]]
    _ended(p, "page-rule", run, True, began, None)
    return {"ok": True, "run": run, "title": "", "panels": [], "similar": {"of": k["of"], "question": k["question"], "level": k["level"]},
            "said": f"It is drawn on this page already: the page kept {where} for “{k['question']}”."}


def _program(live, p, spec, a: dict) -> dict | None:
    """The program rung: the page kept for the most alike question at this place, offered as it is (each panel run and
    checked again with this page's words), with Draft new beside it."""
    began = time.monotonic()
    found = [k for k in kept_at(live, p, a) if k["alike"] >= ALIKE]
    if not found:
        return None
    run = _started(p, "page-finder", "program", None, a["question"], a["by"])
    with within(run):                                # (every event it writes: caused by its run)
        return _offered(live, p, a, found, run, began)


def _offered(live, p, a: dict, found: list, run: str, began: float) -> dict | None:
    for k in found:
        passed, failed = [], []
        for d in k["panels"]:
            x = as_asked(d)
            got, why = check_panel(live, p, x, a["system"], a["window"], a["bind"]) if x else (None, "not one query")
            if got is None:
                failed.append({"title": str(d.get("title") or "a panel")[:120], "why": why})
            else:
                passed.append({**got, **{k2: d[k2] for k2 in ("fit", "quiet", "on", "axis", "repeat", "live", "views")
                                         if k2 in d}})
        if passed:
            _ended(p, "page-finder", run, True, began, None)
            return {"ok": True, "run": run, "title": k["question"][:120], "panels": passed, "dropped": failed,
                    "similar": {"of": k["of"], "question": k["question"], "level": k["level"]},
                    "said": "Offered first: Draft new asks for a new page."}
    _ended(p, "page-finder", run, False, began, "no kept page's panels answer here")
    return None


def _narrow(live, p, spec, a: dict) -> dict | None:
    """The narrow AI rung: the page adapter, a cheap model with a small brief, adapts the page kept for a nearby
    question at this place to this one (its words, a panel swapped), its panels checked as the drafter's are."""
    found = [k for k in kept_at(live, p, a) if k["alike"] >= NEAR]
    if not found:
        return None
    model, daily = qd.ai_of(spec, "page-adapter")
    k = found[0]
    shown = json.dumps([x for x in (as_asked(d) for d in k["panels"]) if x], ensure_ascii=False)
    brief = _brief(spec, a["question"], a["system"], a["bind"], a["about"], "page-adapter", "page-adapter.md")
    brief = brief.replace("KEPT_QUESTION", k["question"], 1).replace("KEPT_PANELS", shown, 1)
    got = converse(live, p, spec, "page-adapter", brief, a["question"], a["system"], a["bind"], a["window"], a["by"],
                   model, daily, rung="narrow-ai", turns_most=3, rounds_most=2)
    if got.get("ok"):
        got["similar"] = {"of": k["of"], "question": k["question"], "level": k["level"]}
    return got


RUNS = {"rule": _rule, "program": _program, "narrow-ai": _narrow, "ai": _ai}


# ---- answering: the ladder

def answer(live, p, ask: dict, by: str = "owner") -> dict:
    """``ask``: ``{question | investigate, of?, after?, fresh?, system?, bind?, where?, place?, window?, start?,
    hint?}``: a new
    question (or, with ``of``, a regeneration of that question, from the rung above ``after``; ``fresh``: the AI rung
    only, "Draft new"; ``start``: the page's panels as saved, given the AI rung as a starting point; ``hint``: ``{source,
    query}``, a query the owner started from). The lowest rung whose block the model declares and that can answer does. Returns ``{ok, of,
    question, rung, rung_words, block, title, plan, panels, dropped, from_page, ...}``, or ``{ok: false, error, of, ...}``. Raises
    qd.Off (no rung: pages off, or AI off and no lower rung) or Refused (nothing asked) before anything is recorded."""
    spec = getattr(p.model, "spec", None)
    if spec is None:
        raise Refused("the model is an ergostat.toml: answering with a page reads an ergostat.yaml model")
    blocks = getattr(spec, "blocks", None) or {}
    ladder = [(r, b) for r, b in LADDER if b in blocks]
    if not ladder:
        qd.ai_of(spec, "page-drafter")               # (raises Off with the words to say)
        raise qd.Off("Pages are off in this project: pages: ask turns them on (uses: modelling: with: {pages: ask})")
    system = str(ask.get("system") or "")
    bind = {k: str(v) for k, v in (ask.get("bind") or {}).items() if k in WORDS and isinstance(v, (str, int)) and str(v)} \
        if isinstance(ask.get("bind"), dict) else {}
    window = float(ask.get("window") or 21600)
    item = str(ask.get("investigate") or "")
    if item and not (item.startswith("ergostat.inbox/") or item.startswith("ergostat.goal/")):
        raise Refused("only an Inbox entry (ergostat.inbox/...) or a goal (ergostat.goal/NAME) is investigated")
    about = ""
    if item:
        bind["item"] = item
        if item.startswith("ergostat.goal/"):
            bind["goal"] = item.split("/", 1)[1]
        question, about = investigation(live, p, item, bind, system, window)
        if str(ask.get("question") or "").strip():     # a question of its own about it (one its role's candidate
            question = question_of(str(ask["question"]))   # proposed: assist.py), answered with what it is about
    else:
        question = question_of(str(ask.get("question") or ""))
    if not question:
        raise Refused("no question: write what you want the page to answer")
    question = question[:500]
    place = place_of(item, str(ask.get("place") or ""))
    of = str(ask.get("of") or "")
    if of and not re.fullmatch(rf"{re.escape(MATERIALIZATION)}/[0-9a-f]{{12}}", of):
        raise Refused(f"of: a question's id ({MATERIALIZATION}/...)")
    regenerated = bool(of)
    order = [r for r, _ in LADDER]
    after = str(ask.get("after") or "")
    if ask.get("rung"):
        tried = [x for x in ladder if x[0] == ask["rung"]]
        if not tried:
            raise qd.Off(f"no block of this project answers at the rung {ask['rung']}")
    elif ask.get("fresh"):
        tried = [x for x in ladder if x[0] == "ai"] or ladder[-1:]
    elif regenerated and after in order:
        tried = [x for x in ladder if order.index(x[0]) > order.index(after)] or [x for x in ladder if x[0] == "ai"] or ladder[-1:]
    else:
        tried = ladder
    if not of:
        suggested = str(ask.get("suggested") or "")[:80] or None
        of = asked(p, question, str(ask.get("where") or ""), place, item, by, suggested)
    start = [x for x in (as_asked(d) for d in ask["start"][:START_MOST] if isinstance(d, dict)) if x] \
        if isinstance(ask.get("start"), list) else []
    h = ask.get("hint")
    hint = {"source": h["source"], "query": h["query"].strip()[:2000]} if isinstance(h, dict) \
        and h.get("source") in qd.SOURCES and isinstance(h.get("query"), str) and h["query"].strip() else None
    before = None
    if regenerated:                                  # the plan drafted last for this question: a new one is asked for
        for e in reversed(p.events.query(n=None, item=of, type=f"{MATERIALIZATION}.drafted")):
            if isinstance((e.get("data") or {}).get("plan"), dict):
                before = e["data"]["plan"]
                break
    a = {"question": question, "system": system, "bind": bind, "window": window, "about": about, "by": by,
         "place": place, "of": of, "investigated": item, "start": start, "hint": hint, "before": before,
         "own": bool(item and str(ask.get("question") or "").strip())}
    got, rung, block, passed = None, None, None, []
    for r, b in tried:
        try:
            got = RUNS[r](live, p, spec, a)
        except qd.Off:
            got = None
        passed.append(r)
        if got is not None and got.get("ok"):
            rung, block = r, b
            break
    rung = rung or (passed[-1] if passed else tried[-1][0])
    block = block or dict(LADDER)[rung]
    if got is None or not got.get("ok"):
        if not any(r == "ai" for r, _ in ladder):
            try:
                qd.ai_of(spec, "page-drafter")
            except qd.Off as e:
                got = {"ok": False, "why": f"no page kept before answers it here. {e}",
                       "panels": [], "dropped": []}
    got = got or {"ok": False, "why": "no rung could answer it", "panels": [], "dropped": []}
    ok = bool(got.get("ok"))
    panels = got.get("panels") or []
    # (drafted by the run that answered, or the last tried: caused by it, so what a block made is traced to its runs)
    p.events.add(f"{MATERIALIZATION}.drafted", item=of, source="ergostat", causedby=got.get("run"), data={
        "question": question, "rung": rung, "block": block, "title": got.get("title") or None,
        "plan": got.get("plan"), "from_page": len(start), "hint": hint, "panels": [x["title"] for x in panels], "dropped": [x["title"] for x in got.get("dropped") or []],
        "cost_usd": got.get("cost_usd") or 0.0, "drafts": 1, "regenerations": 1 if regenerated else 0,
        "regenerated": regenerated, "session": got.get("session"), "similar": (got.get("similar") or {}).get("of"),
        "failed": None if ok else str(got.get("why") or "")[:300], "checked": got.get("checked"),
        **({"page": panels} if by == DESIGNER and ok else {})})   # (the designer's, unasked: drawn when it is opened)
    tried = got.get("tried") or []
    placed = (got.get("placed") or []) if ok else []    # (an AI rung's: a page kept before was placed by the owner)
    for t in tried:                                  # (G6: each query tried, and why each panel is where it is, kept on
        p.events.add(f"{MATERIALIZATION}.tried", item=of, source="ergostat", causedby=got.get("run"), data=t)   # its question)
    for x in placed:
        p.events.add(f"{MATERIALIZATION}.placed", item=of, source="ergostat", causedby=got.get("run"), data=x)
    base = {"of": of, "question": question, "place": place, "rung": rung, "rung_words": qd.RUNGS[rung], "block": block,
            "higher": any(order.index(r) > order.index(rung) for r, _ in ladder), "session": got.get("session"),
            "turns": got.get("turns") or 0, "cost_usd": got.get("cost_usd") or 0.0, "plan": got.get("plan"),
            "from_page": len(start), "checked": got.get("checked")}
    if not ok:
        return {"ok": False, "error": f"Nothing answered it with a page: {got.get('why')}", **base}
    note = got.get("note") or (f"only {len(panels)} panel passed" if len(panels) < LEAST else None)
    return {"ok": True, "title": got.get("title") or "", "panels": panels, "dropped": got.get("dropped") or [],
            "note": note, "similar": got.get("similar"), "said": got.get("said"), "tried": tried, "placed": placed, **base}


# ---- moving a page down the ladder: a page kept for one item, re-asked at its place, proposed for every such page

AGAIN = 2                    # alike questions asked again at a place (answered from the page, or kept there again)


def _every(spec, place: str, key: str) -> tuple[dict, str] | None:
    """Where a page kept for one item at ``place`` goes for every such page (the display change's draft, and its words),
    or None where the model has no such level: a goal's (the ``page: goal`` dashboard), an agent's, an Inbox entry's
    kind (every entry of that kind: ``pages: ergostat.inbox: kinds: KIND:``, the rule rung an entry's page comes to), a
    materialization's items (its own show dashboard, a materialization the model declares)."""
    if place.startswith("ergostat.inbox:") and key.startswith(place.split(":", 1)[1] + "/"):
        kind = place.split(":", 1)[1]
        return {"level": "kind", "materialization": "ergostat.inbox", "kind": kind}, f"every {kind} entry"
    if place == "ergostat.goal":
        return {"name": "goal", "page": "goal"}, "every goal"
    if place == "ergostat.agent":
        return {"name": "agent", "page": "agent"}, "every agent"
    if place.startswith("item:"):
        proj = place[5:]
        k = spec.items.get(proj)
        if k is not None and getattr(k, "where", None) is not None:
            return {"materialization": proj, "role": "show"}, f"every {proj} item"
    return None


def promote(live, p) -> dict:
    """The page promoter (the template's ``page-promoter``, a program): each page kept for one item (level ``item``)
    whose place has had ``AGAIN`` alike questions since (answered from it, or kept there again) is proposed for every
    such page, as a display change made by ``page-promoter`` waiting for the owner in the Inbox: accepted, the rule
    rung answers there from then on. Returns ``{proposed, said}``."""
    from ..numbers import display, proposals as pr
    from ..spec.dashboards import plain_panels
    spec = p.model.spec
    r = qd.run_query(live, p, "sql", "select f.id from item_fields f join item_list l on l.id = f.id "
                     "where f.materialization = 'ergostat.question' and f.field = 'level' and f.value = 'item' "
                     f"and l.state = 'kept' order by l.last desc limit {KEPT_MOST}", "", 86400 * 30)
    out, said = [], []
    for row in r.get("rows") or []:
        of = row[0] if isinstance(row, list) else row
        evs = p.events.query(n=None, item=of, type=f"{MATERIALIZATION}.asked")
        ask = evs[0]["data"] if evs else {}
        place, item = str(ask.get("place") or ""), str(ask.get("investigated") or "")
        a = {"place": place, "of": of, "window": 86400 * 30, "investigated": item, "question": str(ask.get("question") or "")}
        again = len([k for k in kept_at(live, p, a) if k["alike"] >= ALIKE and k.get("by") != DESIGNER])   # the owner's
        n = qd.run_query(live, p, "sql", "select count(*) as n from item_fields where materialization = 'ergostat.question' "
                         "and field = 'similar' and value = :q and id not in (select id from item_fields where "
                         "materialization = 'ergostat.question' and field = 'asked_by' and value = 'page-designer')", "", 86400 * 30,
                         {"q": of})
        again += int(((n.get("rows") or [[0]])[0] or [0])[-1] or 0)   # answered from it since (program, narrow AI)
        if again < AGAIN:
            continue
        key = item.split("/", 1)[1] if "/" in item else ""
        to = _every(spec, place, key)
        own = (getattr(spec, "item_pages", {}) or {}).get(item.split("/")[0] if item else place[5:], {}).get(key)
        if to is None or own is None:
            said.append(f"{of}: kept for one item at {place or 'no place'}; the model has no level for every such page "
                        "here yet" if to is None else f"{of}: its page is no longer saved for {key}")
            continue
        draft, words = to
        try:
            target, edit = display._made(p, spec, {**draft, "panels": plain_panels(own)})
            x = display._change(p, spec, target, edit, f"Make this the page for {words}? (kept for “{a['question'][:80]}”)"
                                if words.endswith(" entry") else f"Make the page kept for “{a['question'][:80]}” the page "
                                f"for {words}", "page-promoter", "promote",
                                f"asked again {again} times at {place}: kept for one, proposed for {words}")
        except pr.ProposalError as e:
            said.append(f"{of}: not proposed: {e}")
            continue
        out.append(x["id"])
        said.append(f"{of}: proposed for {words} ({x['id']})")
    return {"proposed": out, "said": said}


def kept(p, ask: dict, by: str = "owner") -> dict:
    """The owner saved the page for a question (``{of, level, panels, rung?}``): ``ergostat.question.kept``, at that level
    (``item``: for this item only; ``one``: where this page's Save writes; ``every``: every such page in the project;
    ``new``: a new dashboard), with the panels kept (each as saved) and the rung that drafted them, ``person`` when the
    owner changed them by hand."""
    of, level = str(ask.get("of") or ""), str(ask.get("level") or "")
    if not re.fullmatch(rf"{re.escape(MATERIALIZATION)}/[0-9a-f]{{12}}", of) or level not in LEVELS:
        raise Refused(f"kept: of (a question's id) and a level, one of {', '.join(LEVELS)}")
    panels = [x for x in (ask.get("panels") or []) if isinstance(x, dict)][:24] if isinstance(ask.get("panels"), list) else []
    rung = str(ask.get("rung") or "")
    ev = p.events.add(f"{MATERIALIZATION}.kept", item=of, source="ergostat", data={
        "level": level, "kept": panels, "rung": rung if rung in qd.RUNGS else "person",
        "where": str(ask.get("where") or "")[:300] or None, "by": by})
    return {"ok": True, "of": of, "id": ev["id"]}


def dropped(p, ask: dict, by: str = "owner") -> dict:
    """The owner left the page for a question unsaved (``{of}``): ``ergostat.question.dropped``."""
    of = str(ask.get("of") or "")
    if not re.fullmatch(rf"{re.escape(MATERIALIZATION)}/[0-9a-f]{{12}}", of):
        raise Refused("dropped: of, a question's id")
    ev = p.events.add(f"{MATERIALIZATION}.dropped", item=of, source="ergostat", data={"by": by})
    return {"ok": True, "of": of, "id": ev["id"]}


def post(live, path: str, body: bytes, window: float) -> tuple[int, dict]:
    """``POST /api/page/draft`` (``answer``: 200, one that failed too; 409 with ``off`` when nothing can answer; 400 when
    nothing is asked), ``/api/page/kept`` (``kept``) and ``/api/page/dropped`` (``dropped``)."""
    from ..webaccess import who
    try:
        ask = json.loads(body or b"null")
    except (ValueError, RecursionError):
        return 400, {"error": "the request is not JSON"}
    if not isinstance(ask, dict):
        return 400, {"error": "the request is {question | investigate, of, after, fresh, system, bind, where, place}"}
    p = live.get()
    try:
        if path == "page/kept":
            return 200, kept(p, ask, by=who())
        if path == "page/dropped":
            return 200, dropped(p, ask, by=who())
        if ask.get("ready"):                         # opened: the designer's investigation, drafted already (pages: auto)
            from .pagedesigner import ready
            return 200, ready(live, p, str(ask.get("investigate") or ""))
        return 200, answer(live, p, {**ask, "window": ask.get("window") or window}, by=who())
    except qd.Off as e:
        return 409, {"error": str(e), "off": True}
    except qd.Refused as e:
        return 400, {"error": str(e)}
