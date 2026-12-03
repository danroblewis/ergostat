"""The guides shipped with ergostat, by name, for ``ergostat help NAME`` and the MCP tools: the
guides in ``help/``, the format (``spec``, docs/SPEC.md), the guidelines for improving a model
(``modelling``, docs/MODELLING.md), the model tools and where each shows up (``model-tools``,
docs/MODEL-TOOLS.md), claims and trust (``claims``, docs/CLAIMS.md), the owner's decisions and corrections
(``decisions``, docs/DECISIONS.md), messages (``messages``, docs/MESSAGES.md), adding a small control system from
templates (``adding``, docs/ADDING.md), the guide for an agent modelling someone's work (``agent-guide``,
docs/AGENT-GUIDE.md), the craft that makes each diagram look as a professional would draw it
(``modelling-well``, docs/MODELLING-WELL.md), the control patterns a loop is written with (``control-patterns``,
docs/CONTROL-PATTERNS.md), making sensible dashboards and panels (``dashboards``,
docs/DASHBOARDS.md), writing a query in any of the four sources (``querying``, docs/QUERYING.md), and the skills for AI agents (``skills/NAME/SKILL.md``, and
docs/skills/NAME/SKILL.md), and the owner's stories (``stories``, docs/stories: who, when, their words, done when, the
questions each page answers, and what each asks of a model), the reference a modelling agent reads so that a change it
makes keeps each story possible. An installed ergostat has the documents copied into ``help/`` (the stories into
``help/stories/``); a clone reads them from ``docs/``."""

from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
DOCS = {"spec": "SPEC.md", "modelling": "MODELLING.md", "model-tools": "MODEL-TOOLS.md",   # a guide that is a document in docs/
        "claims": "CLAIMS.md", "decisions": "DECISIONS.md", "messages": "MESSAGES.md", "adding": "ADDING.md",
        "agent-guide": "AGENT-GUIDE.md", "modelling-well": "MODELLING-WELL.md", "control-patterns": "CONTROL-PATTERNS.md",
        "dashboards": "DASHBOARDS.md", "querying": "QUERYING.md"}


def guides() -> dict[str, Path]:
    out = {p.stem: p for p in sorted((HERE / "help").glob("*.md")) if p.stem not in DOCS}
    for name, doc in DOCS.items():
        here = HERE / "help" / f"{name}.md"
        out[name] = here if here.is_file() else HERE.parent / "docs" / doc
    for p in sorted((HERE / "skills").glob("*/SKILL.md")):
        out[p.parent.name] = p
    for p in sorted((HERE.parent / "docs" / "skills").glob("*/SKILL.md")):    # a clone's (an install has them in skills/)
        out.setdefault(p.parent.name, p)
    out[STORIES] = stories_dir()
    return dict(sorted(out.items()))


def read(name: str) -> str | None:
    if name == STORIES:
        return stories_text()
    p = guides().get(name)
    return p.read_text(encoding="utf-8") if p is not None and p.is_file() else None


# ---- the owner's stories (docs/stories/NN-NAME.md): reference documents for the agents that model and draft pages

STORIES = "stories"
ASKS = "What this asks of a model"           # each story's section for agents


def stories_dir() -> Path:
    here = HERE / "help" / STORIES
    return here if here.is_dir() else HERE.parent / "docs" / STORIES


def _line(text: str, label: str) -> str:
    """A story's ``**Label:**`` paragraph (or ``Label:`` line), on one line, its emphasis taken out."""
    m = re.search(rf"^(?:\*\*{label}:\*\*|{label}:)(.*(?:\n(?!\s*\n|\*\*|\||#).*)*)", text, re.M)
    return " ".join(m.group(1).replace("**", "").split()) if m else ""


def _section(text: str, title: str) -> str:
    m = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    return m.group(1).strip() if m else ""


def _questions(text: str) -> list[str]:
    """The last column of the story's table (I do, I expect to see, the question it answers), in order."""
    m = re.search(r"^\|.*question it answers.*\|\n\|[-| ]+\|\n((?:\|.*\|\n?)+)", text, re.M | re.I)
    return [r.rstrip().rstrip("|").rsplit("|", 1)[-1].strip() for r in m.group(1).splitlines()] if m else []


def stories() -> list[dict]:
    """Each story, in order: its number, file, title, status (its ``Status:`` line's first sentence, and ``state``:
    built, mockup, draft or approved), who, when, done when, the questions its table answers, the tests that keep it
    possible (its ``Tests:`` line: none, or test files and ids) and what it asks of a model (its section)."""
    out = []
    for p in sorted(stories_dir().glob("[0-9][0-9]-*.md")):
        text = p.read_text(encoding="utf-8")
        head = re.search(r"^# Story \d+: (.*)$", text, re.M)
        status = _line(text, "Status")
        status = re.split(r"\.\s|\.$", status, maxsplit=1)[0]          # its first sentence
        state = ("built" if re.search(r"\bbuilt\b", status) else "mockup" if "mockup" in status
                 else "draft" if "draft" in status else "approved")
        tests = _line(text, "Tests")
        out.append({"n": int(p.name[:2]), "file": p.name, "title": head.group(1).strip() if head else p.stem,
                    "status": status, "state": state,
                    "who": _line(text, "Who"), "when": _line(text, "When") or _line(text, "Start"),
                    "done": _line(text, "Done when"),
                    "questions": _questions(text),
                    "tests": [] if not tests or tests.startswith("none") else [t.strip() for t in tests.split(",")
                                                                               if t.strip()],
                    "asks": _section(text, ASKS), "path": p})
    return out


def story(n: int | str) -> str | None:
    """Story ``n`` whole (its number, or its file's name), or None."""
    for s in stories():
        if str(n).lstrip("0") == str(s["n"]) or str(n) in (s["file"], s["path"].stem):
            return s["path"].read_text(encoding="utf-8")
    return None


def stories_text() -> str:
    """The stories, a few lines each: who, when, done when; and how to read one whole."""
    out = ["The owner's stories (docs/stories): each says what a person does on the page, what they expect to see, the "
           "question it answers, and what it asks of a model. A change to the model must not make a built story "
           "impossible; a page drafted for one of their questions answers it as the story says. One whole: "
           "`ergostat help stories N` (MCP: stories with n).", ""]
    for s in stories():
        out.append(f"{s['n']}. {s['title']} ({s['status']})")
        for k, w in (("who", "who"), ("when", "when"), ("done", "done when")):
            if s[k]:
                out.append(f"   {w}: {s[k]}")
    return "\n".join(out)


def asks_text() -> str:
    """For an agent that changes the model's structure and has no tools to read them (the redesigner, the architecture
    review): each story's *What this asks of a model*, under one heading."""
    out = ["## The owner's stories: what each asks of a model", "",
           "Each is something the owner does on the page (docs/stories). A change must not make a built story "
           "impossible on this model: keep what it asks (never drop or rename away the relation story 4 needs, the "
           "`goal:`, `out:` and sensor story 3 follows); a mockup's asks are what it will need.", ""]
    for s in stories():
        out += [f"### Story {s['n']}: {s['title']} ({s['state']})", "", s["asks"].split("\n", 2)[-1].strip()
                if s["asks"].startswith("For modelling agents") else s["asks"], ""]
    return "\n".join(out).strip()


def questions_text() -> str:
    """For an agent that drafts a page: each story's page and the questions it answers, in order."""
    out = ["## The owner's stories: the questions their pages answer", "",
           "When the owner's question is one of these, the page answers it as the story does, in its order (the whole "
           "story: `ergostat help stories N`).", ""]
    for s in stories():
        when = f", when {s['when'].rstrip('.')}" if s["when"] else ""
        out.append(f"- Story {s['n']}, {s['title']} ({s['state']}){when}: " + " · ".join(s["questions"]))
    return "\n".join(out)
