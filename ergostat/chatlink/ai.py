"""A narrow-AI linker (``ai``): one method among the others, never the only one, run only when asked, and costed. A
small model (haiku) is given a session's texts, numbered, and the items they may name (each id with its name), and
says for each text the ids it refers to. Its answer is a link like any other's: inferred (invariant 11), at
``CONFIDENCE``, fused with what the other methods found (``link_texts(..., extra=...)``).

The page never runs it: the bench does (research/textlink/bench/ai_run.py, which asks the model and keeps each answer,
so the scoreboard is read again without spending anything). Nothing here starts a model: ``asker(prompt)`` is given
(it returns the answer's words and their cost), so ergostat never spends outside its budget (tests/test_modeller_budget
``test_only_listed_ai_starts``). Standard library only."""

from __future__ import annotations

import json
import re

CONFIDENCE = 0.8
DOUBTED = 0.6         # a word method's link the AI was asked about and did not give: its confidence times this
MODEL = "haiku"
TEXTS_A_CALL = 40          # texts asked about in one call
TEXT_MOST = 700            # characters of a text given
ITEMS_MOST = 60            # items given in one call

PROMPT = """You read an AI agent's work session and say which tracked items each numbered text refers to.

Items (id: name):
{items}

Texts:
{texts}

For each text, list the ids of every item it refers to, by id, by its name or a paraphrase, by a pronoun or a
description ("the second one", "that bug", "the crash"), or in passing. A word that only happens to appear in an item's
name is not a reference. A text about no item gets an empty list. Answer with JSON only, no prose:
{{"1": ["id", ...], "2": [], ...}}"""


def _answer(raw: str) -> dict:
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        got = json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}
    return got if isinstance(got, dict) else {}


def owners(texts, ix, asker) -> tuple[dict, float]:
    """The owner's messages in resident prompts (``- ergostat.message/... from owner at ...: WORDS``), asked about as
    texts of their own: ``{(event, where, n): [[item, start, end], ...]}``, the span the message's words."""
    from . import OWNER_LINE
    parts = []
    for t in texts:
        if t.role != "user":
            continue
        for m in OWNER_LINE.finditer(t.text):
            words = m.group(0).split(": ", 1)[-1]
            parts.append((t, m.start() + len(m.group(0)) - len(words), m.end(), words))
    if not parts:
        return {}, 0.0
    ids = [i for i in dict.fromkeys(i for t, _, _, _ in parts for i in t.listed + [x["item"] for x in t.links])
           if i in ix.items and not i.startswith("ergostat.message/")][:ITEMS_MOST]
    items = "\n".join(f"- {i}: {(ix.items[i].name or '')[:160]}" for i in ids)
    body = "\n".join(f"{n}. [owner] {' '.join(w.split())[:TEXT_MOST]}" for n, (_, _, _, w) in enumerate(parts, 1))
    raw, cost = asker(PROMPT.format(items=items, texts=body))
    got = _answer(raw)
    out: dict = {}
    for n, (t, a, b, _) in enumerate(parts, 1):
        for x in got.get(str(n)) or ():
            if str(x) in ix.items:
                out.setdefault((t.event, t.where, t.n), []).append([str(x), a, b])
    return out, cost


def link(texts, ix, asker, context: bool = True) -> tuple[dict, float]:
    """``{(event, where, n): [item, ...]}`` for the session's texts (chatlink ``texts_of``), and the spend. The items
    given are those its turns list and those any method found (any confidence), at most ``ITEMS_MOST``; with
    ``context``, each turn's queue (each item's state) and what the earlier turns' calls acted on, never this turn's
    calls (a text's own call is what a natural label hides)."""
    out: dict = {}
    spent = 0.0
    mine = [t for t in texts if t.role != "user"]
    for k in range(0, len(mine), TEXTS_A_CALL):
        part = mine[k:k + TEXTS_A_CALL]
        ids: list[str] = []
        for t in part:
            ids += t.listed + t.before + [x["item"] for x in t.links] + [i for _, _, its in t.history for i in its]
        ids = [i for i in dict.fromkeys(ids) if i in ix.items][:ITEMS_MOST]
        if not ids:
            continue
        items = "\n".join(f"- {i}: {(ix.items[i].name or '')[:160]}" for i in ids)
        lines, turn = [], None
        for n, t in enumerate(part, 1):
            if context and t.turn != turn:                # (the turn's queue and what earlier turns acted on)
                turn = t.turn
                given = ", ".join(f"{i} [{t.states[i]}]" if i in t.states else i for i in t.listed[:20])
                done = list(dict.fromkeys(f"{v} {x}" for tu, v, its in t.history if tu < t.turn for x in its))[-12:]
                lines.append(f"(turn {t.turn}: the agent was given {given or 'nothing listed'}"
                             + (f"; earlier turns it did: {', '.join(done)}" if done else "") + ")")
            lines.append(f"{n}. [{t.role}] {' '.join(t.text.split())[:TEXT_MOST]}")
        raw, cost = asker(PROMPT.format(items=items, texts="\n".join(lines)))
        spent += cost
        got = _answer(raw)
        for n, t in enumerate(part, 1):
            said = got.get(str(n))
            if isinstance(said, list):
                out[(t.event, t.where, t.n)] = [str(x) for x in said if str(x) in ix.items]
    return out, spent
