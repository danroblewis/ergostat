"""The Query page's assistant (the owner, 2026-12-06: "open an AI agent session on the Query page that knows the query
and the panels I'm looking at ... a TENTATIVE change: the page shows what would happen if the change were made"; "yes,
man, come on, do that, work on it").

It is a loop of the modelling template (``assistant: ask``), as the page drafter is (``pagedrafter.py``):

- **The work is asks**: each thing the owner says to it on the Query page is an item of the built-in materialization
  ``ergostat.query-ask`` (``asked``: the words, the page's query, the sections it showed). A question is ``answered``;
  a change asked for is ``previewed`` (what it would do, worked out before anything is written: ``previews.py``) and
  proposed as an ``ergostat.model-change`` (``numbers/improve.submit``, the owner's words its evidence), then
  ``applied`` when the change is written (by the owner in the Inbox, or by the accept policy) or ``denied`` when it is
  dismissed, refused or let go; one that cannot be proposed is ``failed``, with why.
- **One role, "answer on the Query page"**, filled down the ladder (invariant 5): the program ``page-answers`` reads
  the asks it can (``RULES``: a goal's setpoint, a parameter, a declared law's parameter, a field's type, the answer
  drawn as another shape, what the page shows) with no AI; the AI agent ``page-assistant`` (with ``ai: true``) answers
  anything else, and a change it asks for is said in the program's words, so ergostat works out its preview and its
  edit exactly as for one asked plainly. Each answer is a recorded run of its block with its rung (invariant 4).
- **Its conversation is a session** (``session/page-assistant-CONVERSATION``), its lines in Claude Code's own form, so
  the page draws it with the Transcript (C18) as any session.
- **Held like any agent** (invariants 3, 6, 12): asked only, never on its own; it writes nothing to the model itself
  (a change is a proposal, the owner's or the policy's to write); the AI rung bounded (``PER_CALL`` dollars a call,
  counted against modelling's ``ai-daily``) and given only what the page shows and the model's own words."""

from __future__ import annotations

import json
import re
import threading
import time
import uuid
from urllib.parse import quote

from ..durations import human as dur
from . import drafter as qd
from . import previews as pv

MATERIALIZATION = "ergostat.query-ask"
STATES = ["asked", "answered", "previewed", "applied", "denied", "failed"]
RULE, AI = "page-answers", "page-assistant"          # the role's blocks, the lowest rung first (the template's)
RUNG_OF = {RULE: "program", AI: "ai"}
PER_CALL = 0.50              # dollars one AI call may spend (its --max-budget-usd, and its reservation of ai-daily)
SECONDS = 300.0              # one AI answer's time, at most
SECTIONS_MOST = 10           # the page's sections told, at most
SHOWN_MOST = 900             # characters of what one section shows, at most
CONV = re.compile(r"^[a-z0-9]{6,24}$")
NAME = r"[a-z][a-z0-9_-]*"
NUM = r"[-+]?\d+(?:\.\d+)?"
WRITTEN = ("accepted", "verified", "regressed")
LET_GO = ("dismissed", "refused", "failed", "rejected", "sent-back", "superseded")


class Off(Exception):
    """The assistant is not in this model (``assistant: ask`` turns it on): said to the owner, nothing runs."""


def kind():
    """``ergostat.query-ask``: one thing asked of the Query page's assistant (the module's docstring). Only ergostat
    writes one."""
    from ..spec.ir import ItemKind, _words_name
    k = ItemKind(MATERIALIZATION, f"{MATERIALIZATION}/*", list(STATES), {f"{MATERIALIZATION}.{s}": s for s in STATES},
                 ["words", "conversation", "query", "source", "system", "sections", "message", "rung", "block", "how", "answer",
                  "title", "subject", "preview", "change", "why", "cost_usd"], {}, None,
                 "each thing the owner asked of the Query page's assistant: their words and the page they asked it on; "
                 "answered, or a change previewed (exact from the record, or simulated from the model) and proposed, "
                 "then applied or denied; the rung that answered and its cost (built in, with modelling's assistant: ask)",
                 sealed=True, finished=["answered", "applied", "denied", "failed"], lost=["denied", "failed"],
                 fold={"cost_usd": "sum"})
    k.display = _words_name("words")
    return k


def on(spec) -> bool:
    return RULE in (getattr(spec, "blocks", None) or {})


def ai_on(spec) -> bool:
    return AI in (getattr(spec, "blocks", None) or {})


def item_of(aid: str) -> str:
    return aid if aid.startswith(MATERIALIZATION + "/") else f"{MATERIALIZATION}/{aid}"


def session_of(conv: str) -> str:
    return f"session/{AI}-{conv}"


# ---- its conversation: one session, its lines as Claude Code writes them (drafter.Kept, carried on across asks)

class Chat(qd.Kept):
    """The conversation ``conv``: a session item ``session/page-assistant-CONV`` whose transcript is a file in the state
    directory, each line also the ``claude.*`` event the transcript reader would make of it. Carried on across asks:
    its file is kept, its lines numbered on from the last."""

    def __init__(self, p, conv: str, model: str, run: str):
        from ..session import display_path
        self.p, self.run, self.model, self.agent = p, run, model, AI
        self.item = session_of(conv)
        self.file = p.dir / "sessions" / f"{AI}-{conv}.jsonl"
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.shown = "file:" + display_path(self.file, p)
        self.seen, self.began = set(), time.time()
        lines = self.file.read_text(encoding="utf-8").splitlines() if self.file.exists() else []
        self.n, self.last, self.sid = len(lines), None, None
        for raw in lines:
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            self.sid = self.sid or d.get("sessionId")
            self.last = d.get("uuid") or self.last
        self.fresh = not lines
        if self.fresh:
            self.file.write_text("")
            self.sid = str(uuid.uuid4())

    def open(self, words: str) -> None:
        """Its session started (the first ask), or taken up again (each one after)."""
        self.p.events.add("session.started", item=self.item, source=AI, causedby=self.run, data={
            "role": AI, "model": self.model, "started": self.began, "session_id": self.sid, "transcript": self.shown,
            "run": self.run, "block": AI, "rung": qd.RUNGS["ai"], "asked": words[:300]})


# ---- what the page shows, in words (both rungs are told it)

def page_words(live, p, ctx: dict, window: float) -> tuple[str, list[dict]]:
    """The page as the owner sees it: its source and query, then each section it shows (its heading, its query, what
    its answer is: shape, size, columns, first rows), each asked again here as the page asks it; and the solver's
    account of where it put each, when the page sends one. Returns the words and the sections as run."""
    system = str(ctx.get("system") or "")
    source, query = str(ctx.get("source") or "model"), str(ctx.get("query") or "")
    lines = [f"The Query page{' of system ' + system if system else ''}, its window the last {dur(window)}.",
             f"Its query ({source}):", "```", query or "(empty)", "```"]
    run = []
    sections = [s for s in (ctx.get("sections") or []) if isinstance(s, dict) and isinstance(s.get("query"), str)]
    if not sections and query.strip() and source == "model":
        from . import pagedrafter as pd
        if pd.bare(query):                          # a bare slice: its sections, as the page draws them (story 11)
            res = pd.explored(live, p, _whole(query, system), system, window, {})
            sections = [{"section": x.get("section"), "query": x["query"],
                         "heading": str(x.get("section") or "a section").capitalize()
                         + (f" of {x['materialization']}" if x.get("materialization") else "")}
                        for x in res.get("sections") or [] if isinstance(x.get("query"), str)]
    if not sections and query.strip():
        sections = [{"section": "answer", "heading": "its answer", "query": query, "source": source}]
    for s in sections[:SECTIONS_MOST]:
        src = str(s.get("source") or "model")
        res = qd.run_query(live, p, src, _whole(s["query"], system) if src == "model" else s["query"], system, window, {})
        said = qd.shown(res)[:SHOWN_MOST]
        name = str(s.get("heading") or s.get("section") or "a section")
        run.append({"section": str(s.get("section") or ""), "heading": name, "query": s["query"], "shown": said,
                    "size": s.get("size")})
        lines += [f"\nSection {name}" + (f" ({s['size']} wide)" if s.get("size") else "") + ":",
                  f"  query: {s['query']}", "  shows: " + said.replace("\n", "\n    ")]
    if len(sections) > SECTIONS_MOST:
        lines.append(f"\n(and {len(sections) - SECTIONS_MOST} more sections, not told)")
    if isinstance(ctx.get("trace"), str) and ctx["trace"].strip():
        lines += ["\nWhy each is where it is (the layout's own account):", ctx["trace"].strip()[:2000]]
    return "\n".join(lines), run


def _whole(query: str, system: str) -> str:
    """A model query as the page asks it: ``$system`` with no system chosen is the whole model (``all``)."""
    return query if system else re.sub(r"\$system\b", "all", query)


def model_words(spec) -> str:
    """The model's parts an ask may name: its goals and setpoints, its parameters and values, its materializations and their
    fields with their types, its blocks with a declared law."""
    out = []
    if spec.goals:
        out.append("Goals: " + "; ".join(f"{g} holds {x.of} {x.hold}" for g, x in spec.goals.items()))
    if spec.parameters:
        out.append("Parameters: " + "; ".join(f"{n} = {x.value}" + (f" {x.unit}" if x.unit else "")
                                              for n, x in spec.parameters.items() if not x.table))
    own = {n: k for n, k in spec.items.items() if not n.startswith("ergostat.") and n != "session"}
    if own:
        out.append("Materializations: " + "; ".join(
            f"{n} ({', '.join(f'{f}: {d.type}' for f, d in (getattr(k, 'declared', None) or {}).items()) or 'no fields typed'})"
            for n, k in own.items()))
    laws = {n: b.law for n, b in spec.blocks.items() if getattr(b, "law", None) is not None}
    if laws:
        out.append("Declared laws: " + "; ".join(f"{n}: {l.kind} {l.params}" for n, l in laws.items()))
    return "\n".join(out) or "The model declares no goals, parameters or materializations of its own yet."


# ---- the program rung: the asks it reads (RULES), each worked out exactly as said

TYPES = ("text", "number", "integer", "boolean", "time", "duration", "map")
RULES = [
    ("goal", re.compile(rf"^(?:please\s+)?(?:set|hold|put|move|change|try)?\s*(?:the\s+)?goal\s+({NAME})(?:'s\s+setpoint|\s+setpoint)?"
                        rf"\s+(?:to|at|=)?\s*(<=|>=|==|<|>)?\s*({NUM})\s*[.!]?$", re.I)),
    ("law", re.compile(rf"^(?:please\s+)?(?:set|change|try)?\s*(?:the\s+)?block\s+({NAME})(?:'s|\.)\s*({NAME})\s+(?:to|=|at)\s*(\S+?)\s*[.!]?$", re.I)),
    ("parameter", re.compile(rf"^(?:please\s+)?(?:set|change|try|what\s+if)?\s*(?:the\s+)?(?:parameter\s+)?({NAME})\s+(?:to|=|is|were|was)\s+({NUM}\s*[a-z]*)\s*[.!?]?$", re.I)),
    ("field", re.compile(rf"^(?:please\s+)?(?:make|type|set)\s+({NAME})\.({NAME})\s+(?:a|an|as|to)?\s*(?:a\s+|an\s+)?({'|'.join(TYPES)})\s*[.!]?$", re.I)),
    ("field-of", re.compile(rf"^(?:please\s+)?(?:make|type|set)\s+(?:the\s+)?(?:field\s+)?({NAME})\s+of\s+({NAME})\s+(?:a|an|as|to)?\s*(?:a\s+|an\s+)?({'|'.join(TYPES)})\s*[.!]?$", re.I)),
    ("shape", re.compile(r"^(?:please\s+)?(?:show|draw|see)\s+(?:it|this|that|the answer)?\s*as\s+(?:a\s+|an\s+)?([a-z-]+)\s*[.!]?$", re.I)),
    ("describe", re.compile(r"^(?:what(?:'s| is| does)?\s+(?:this|on this|the)?\s*page\b.*|what am i (?:looking at|seeing).*|"
                            r"describe(?: (?:this|the) page)?.*|explain (?:this|the) page.*|what is shown.*)$", re.I)),
]
SHAPES = ("table", "series", "graph", "dynamics", "control", "process", "stat", "log", "transcript", "bars", "histogram",
          "timeline", "states")
FORMS = ("set goal NAME to <= 5 · set parameter NAME to 3 · set block NAME's PARAMETER to 2 · make MATERIALIZATION.FIELD a "
         "number · show it as table · what is on this page")


def read(text: str, spec) -> dict | None:
    """What the program rung makes of ``text``: ``{what, ...}`` (``RULES``), or None when it reads none of them."""
    t = " ".join(str(text or "").split())
    for what, rx in RULES:
        m = rx.match(t)
        if m is None:
            continue
        g = m.groups()
        if what == "goal" and g[0] in spec.goals:
            return {"what": "goal", "goal": g[0], "op": g[1] or spec.goals[g[0]].hold.op, "value": float(g[2])}
        if what == "law" and g[0] in spec.blocks:
            return {"what": "law", "block": g[0], "key": g[1], "value": g[2]}
        if what == "parameter" and g[0] in spec.parameters:
            return {"what": "parameter", "parameter": g[0], "value": g[1].strip()}
        if what == "field" and g[0] in spec.items:
            return {"what": "field", "materialization": g[0], "field": g[1], "type": g[2].lower()}
        if what == "field-of" and g[1] in spec.items:
            return {"what": "field", "materialization": g[1], "field": g[0], "type": g[2].lower()}
        if what == "shape" and g[0].lower() in SHAPES:
            return {"what": "shape", "shape": g[0].lower()}
        if what == "describe":
            return {"what": "describe"}
    return None


def with_shape(query: str, shape: str) -> str:
    """The model query drawn as ``shape``: its last ``| as X`` replaced, else ``| as SHAPE`` added."""
    q = query.rstrip()
    m = re.search(r"\|\s*as\s+[a-z-]+\s*$", q)
    return (q[:m.start()].rstrip() if m else q) + f" | as {shape}"


def query_href(system: str, query: str) -> str:
    return f"{'/' + quote(system) if system else ''}/query?source=model&q={quote(query)}"


# ---- the edits a change makes (the model-change machinery's form: numbers/improve.edits)

def goal_edit(spec, name: str, setpoint) -> dict:
    return {"part": f"goal.{name}", "set": {"hold": str(setpoint)}}


def parameter_edit(spec, name: str, value: float) -> dict:
    from ..numbers import improve as im
    from ..numbers import proposals as pr
    return im.joined([pr._value_edit(spec.parameters[name], value)])


def field_edit(spec, materialization: str, field_name: str, type_text: str) -> dict:
    """``fields: {FIELD: {type: T}}`` on the materialization as it is written: its field's ``type:`` set (or added), the
    field added under ``fields:``, or ``fields:`` added under the materialization's name."""
    from pathlib import Path

    from ..numbers import improve as im
    from ..numbers import yamledit as ye
    k = spec.items[materialization]
    w = getattr(k, "defined", None) or getattr(k, "where", None)
    if w is None:
        raise ValueError(f"materialization {materialization}: where it is written is not known")
    path = Path(str(w.file))
    path = path if path.is_absolute() else Path(spec.files[0]).parent / path
    ye.own(w, f"materialization {materialization}")
    ls = ye.lines_of(path)
    at = next((i for i in range(min(w.line, len(ls)) - 1, -1, -1) if re.match(rf"^\s*{re.escape(materialization)}\s*:", ls[i])), None)
    if at is None:
        raise ValueError(f"materialization {materialization}: its name is not found above line {w.line}")
    base = ye.indent(ls[at])
    end = next((j for j in range(at + 1, len(ls)) if ls[j].strip() and ye.indent(ls[j]) <= base), len(ls))
    fl = next((j for j in range(at + 1, end) if re.match(r"^\s*fields\s*:\s*(#.*)?$", ls[j])), None)
    rel = str(path.relative_to(Path(spec.files[0]).parent)) if path.is_relative_to(Path(spec.files[0]).parent) else str(path)

    def hunk(line: int, old: list[str], new: list[str]) -> dict:
        return {"file": rel, "hunks": [{"line": line, "old": old, "new": new}]}

    if fl is None:                                   # no fields: yet: added under its name, a key a line
        child = " " * (base + 2)
        return im.joined(im.edits(spec, [hunk(at + 2, [], [f"{child}fields:", f"{child}  {field_name}: {{type: {type_text}}}"])]))
    fi = ye.indent(ls[fl])
    fend = next((j for j in range(fl + 1, end) if ls[j].strip() and ye.indent(ls[j]) <= fi), end)
    hit = next((j for j in range(fl + 1, fend) if re.match(rf"^\s*{re.escape(field_name)}\s*:", ls[j])), None)
    if hit is None:                                  # the field not declared: added, typed
        child = next((" " * ye.indent(ls[j]) for j in range(fl + 1, fend) if ls[j].strip()), " " * (fi + 2))
        return im.joined(im.edits(spec, [hunk(fl + 2, [], [f"{child}{field_name}: {{type: {type_text}}}"])]))
    line = ls[hit]
    m = re.match(rf"^(\s*{re.escape(field_name)}\s*:\s*)(.*)$", line)
    head, rest = m.group(1), m.group(2)
    if rest.startswith("{"):                         # inline: {type: T, ...}
        inner = rest.strip()[1:-1].strip() if rest.strip().endswith("}") else None
        if inner is None:
            raise ValueError(f"{materialization}.{field_name}: its map is not on one line; write its type: by hand")
        parts = [x for x in re.split(r",\s*(?![^{\[]*[}\]])", inner) if x.strip() and not re.match(r"^\s*type\s*:", x)]
        new = head + "{" + ", ".join([f"type: {type_text}", *parts]) + "}"
        return im.joined(im.edits(spec, [hunk(hit + 1, [line], [new])]))
    if rest.strip() and not rest.strip().startswith("#"):   # the short form, FIELD: TYPE
        return im.joined(im.edits(spec, [hunk(hit + 1, [line], [f"{head}{type_text}"])]))
    cend = next((j for j in range(hit + 1, fend) if ls[j].strip() and ye.indent(ls[j]) <= ye.indent(line)), fend)
    t = next((j for j in range(hit + 1, cend) if re.match(r"^\s*type\s*:", ls[j])), None)
    if t is not None:
        return im.joined(im.edits(spec, [hunk(t + 1, [ls[t]], [re.sub(r"type\s*:.*$", f"type: {type_text}", ls[t])])]))
    child = " " * (ye.indent(line) + 2)
    return im.joined(im.edits(spec, [hunk(hit + 2, [], [f"{child}type: {type_text}"])]))


# ---- an ask, worked out

class Ask:
    """One ask in flight: its item, its run, its conversation, and what it said."""

    def __init__(self, live, p, spec, aid: str, conv: str, words: str, ctx: dict, window: float, message: str | None):
        self.live, self.p, self.spec, self.aid, self.conv, self.words = live, p, spec, aid, conv, words
        self.ctx, self.window, self.message = ctx, window, message
        self.system = str(ctx.get("system") or "")
        self.block = RULE


def _started(p, block: str, words: str, model: str | None = None) -> str:
    rung = RUNG_OF[block]
    return p.events.add("agent.started", item=block, source="ergostat", data={
        "trigger": "asked", "by": "owner", "kind": "ai" if rung == "ai" else "program", "rung": qd.RUNGS[rung],
        **({"model": model} if model else {}), "asked": words[:300]})["id"]


def _ended(p, block: str, run: str, ok: bool, began: float, why: str | None = None, usd: float = 0.0) -> None:
    p.events.add("agent.ran" if ok else "agent.failed", item=block, source="ergostat", causedby=run, data={
        "exit": 0 if ok else 1, "seconds": round(time.monotonic() - began, 3), "note": None if ok else (why or "")[:300],
        **({"ai": {"cost_usd": round(usd, 6)}} if usd else {})})


def step(p, aid: str, state: str, data: dict, causedby: str | None = None) -> dict:
    return p.events.add(f"{MATERIALIZATION}.{state}", item=item_of(aid), source="ergostat", causedby=causedby, data=data)


def given(a: Ask, page: str) -> str:
    """What the assistant was given, in one line: the page's query, its sections, and their arrangement when told."""
    n = page.count("\nSection ")
    q = " ".join(str(a.ctx.get("query") or "").split())
    return (f"*Given:* the query `{q or '(none)'}`, {n} section{'s' * (n != 1)} and what each answers"
            + (", and where each is" if a.ctx.get("trace") else "") + ".")


def _signed(block: str) -> str:
    return f"\n\n({block}, {qd.RUNGS[RUNG_OF[block]]})"


def work(a: Ask) -> None:
    """The ask answered down the ladder: the program rung when it reads the words, else the AI rung (with ``ai: true``),
    else said what the program reads. Never raises: a failure is the ask's, said in the conversation."""
    p, spec = a.p, a.spec
    began = time.monotonic()
    got = read(a.words, spec)
    block = RULE if got is not None or not ai_on(spec) else AI
    model = qd.ai_of(spec, AI)[0] if block == AI else None
    run = _started(p, block, a.words, model)
    a.block = block
    chat = Chat(p, a.conv, model or "program", run)
    usd, ok, why = 0.0, True, None
    try:
        page, _ = page_words(a.live, p, a.ctx, a.window)
        if got is None and block == AI:
            got, said, usd = _ai(a, chat, page)
            if got is None:
                text = said
                state, data = "answered", {"rung": "ai", "block": AI, "how": "answered"}
            else:                                    # a change it asked for, in the program's words: carried out by
                _ended(p, AI, run, True, began, None, usd)   # the program, in a run of its own (one block a flow)
                chat.line("assistant", (said + "\n\n" if said else "") + "I asked the program for it: it works out what it "
                          "would do, then proposes it." + _signed(AI))
                block, began, usd = RULE, time.monotonic(), 0.0
                run = _started(p, RULE, a.words)
                a.block = RULE
                text, state, data = _carry(a, got, page, run)
                data.update(rung="ai", block=RULE)
        elif got is None:
            text = ("I read only these asks without AI, and AI is off here (ai: true turns the AI rung on): " + FORMS +
                    ". Name a part as the model names it.")
            state, data = "answered", {"rung": "program", "block": RULE, "how": "not read"}
        else:
            text, state, data = _carry(a, got, page, run)
            data.update(rung="program", block=RULE)
        if chat.n <= 1:                              # its first answer says what it was given (story 22, row 1)
            text = given(a, page) + "\n\n" + text
        chat.line("assistant", text + _signed(block))
        step(p, a.aid, state, {**data, **({"cost_usd": round(usd, 6)} if usd else {}), "answer": text[:4000]},
             causedby=run)
    except Exception as e:                           # a failure is the ask's, never the page's
        ok, why = False, f"{type(e).__name__}: {e}"
        try:
            chat.line("assistant", f"I could not work that out: {why}" + _signed(block))
        except Exception:
            pass
        step(p, a.aid, "failed", {"why": why[:500], "block": block, "rung": RUNG_OF[block]}, causedby=run)
    finally:
        try:
            chat.ended(ok, usd, 1, why or "")
        except Exception:
            pass
        _ended(p, block, run, ok, began, why, usd)
        if a.message:
            from ..messages import deliver
            try:
                deliver.answered(p, a.message, "answered on the Query page", by=block, run=run, session=chat.item)
            except Exception:
                pass


def _carry(a: Ask, got: dict, page: str, run: str) -> tuple[str, str, dict]:
    """An ask the program reads, carried out: its answer in Markdown, the ask's next state and what to record."""
    from ..spec.ir import Setpoint
    p, spec, what = a.p, a.spec, got["what"]
    if what == "describe":
        return _described(a, page), "answered", {"how": "described"}
    if what == "shape":
        q = str(a.ctx.get("query") or "")
        if str(a.ctx.get("source") or "model") != "model" or not q.strip():
            return "Only a model query is drawn as another shape here: run one first.", "answered", {"how": "query"}
        new = with_shape(q, got["shape"])
        res = qd.run_query(a.live, p, "model", new, a.system, a.window, {})
        said = qd.shown(res).split("\n")[0]
        return (f"*Exact, run now:* `{new}` answers {said}.\n\n[Draw it here]({query_href(a.system, new)}) "
                f"(the page as it is stays one click back)."), "answered", {"how": "query", "query": new}
    if what == "goal":
        sp = Setpoint(got["op"], got["value"])
        past = pv.goal_past(p, spec, got["goal"], sp)
        sim = pv.simulate(p, spec, {f"goal.{got['goal']}": str(got["value"])})
        title = f"goal {got['goal']}: {spec.goals[got['goal']].hold} → {sp}"
        return _proposed(a, run, "control", [f"goal.{got['goal']}"], goal_edit(spec, got["goal"], sp), title,
                         [past, sim], f"goal.{got['goal']}")
    if what == "parameter":
        from ..numbers import proposals as pr
        prm = spec.parameters[got["parameter"]]
        value = pr.parse_value(prm, got["value"])
        sim = pv.simulate(p, spec, {got["parameter"]: got["value"]})
        try:
            fit = pr.whatif_fit(p, {got["parameter"]: got["value"]})
            b, af = ((fit.get("fit_before") or {}).get("total") or {}), ((fit.get("fit_after") or {}).get("total") or {})
            sim["notes"] = [*(sim.get("notes") or []), f"its replay of the reference window: scaled error "
                            f"{pv._num(b.get('nmse'))} → {pv._num(af.get('nmse'))} (lower follows the record better)"]
        except Exception:
            pass
        title = f"parameter {prm.name}: {prm.value} → {value}"
        return _proposed(a, run, "parameter", [f"parameter.{prm.name}"], parameter_edit(spec, prm.name, value), title,
                         [sim], f"parameter.{prm.name}")
    if what == "law":
        sim = pv.simulate(p, spec, {f"block.{got['block']}.{got['key']}": got["value"]})
        text = (pv.markdown(sim) + f"\n\nSimulated only: a declared law's parameter is written in block "
                f"{got['block']}'s `law:` by hand; nothing was proposed.")
        return text, "answered", {"how": "simulated", "preview": _slim(sim)}
    if what == "field":
        past = pv.refold(p, spec, got["materialization"], got["field"], got["type"])
        title = f"{got['materialization']}.{got['field']}: typed {got['type']}"
        return _proposed(a, run, "structure", [f"items.{got['materialization']}"],
                         field_edit(spec, got["materialization"], got["field"], got["type"]), title, [past],
                         f"items.{got['materialization']}")
    raise ValueError(f"nothing reads {what}")


def _slim(x: dict) -> dict:
    return json.loads(json.dumps(x, default=str))


def _described(a: Ask, page: str) -> str:
    """What the page shows, in the program's words: its query, then each section, its query and what it answers."""
    _, run = page_words(a.live, a.p, a.ctx, a.window)
    if not run:
        return "The page shows nothing yet: no query has been run."
    out = [f"The page asks `{str(a.ctx.get('query') or '').strip()}` and shows {len(run)} "
           f"section{'s' * (len(run) != 1)}:"]
    for s in run:
        first = s["shown"].split("\n")[0]
        q = " ".join(s["query"].split())
        out.append(f"- **{s['heading']}**: {first}. Its query: `{q}`")
    return "\n".join(out)


def _proposed(a: Ask, run: str, kind: str, parts: list[str], edit: dict, title: str, previews: list[dict],
              subject: str) -> tuple[str, str, dict]:
    """The previews said, then the change proposed through the model-change machinery (the owner's words its evidence),
    and what became of it: waiting (in the Inbox, or for the judge), or why it was not proposed."""
    from ..numbers import improve as im
    shown = "\n\n".join(pv.markdown(x) for x in previews)
    brief = "; ".join(x.get("said") or "" for x in previews if x.get("how") == pv.EXACT) or \
        "simulated before and after on the Query page"
    raw = {"kind": kind, "parts": parts, "edit": edit, "title": title, "confidence": 0.5,
           "reasons": [{"says": f"the owner asked on the Query page: \"{a.words[:200]}\"; previewed: {brief}"[:900],
                        "evidence": f"asked:{a.message}" if a.message else "rule:parameter-assessment"}]}
    got = im.submit(a.p, a.block, raw, run=run)
    data = {"how": "previewed", "title": title, "subject": subject, "preview": [_slim(x) for x in previews]}
    if got.get("status") == "proposed":
        cid = got["id"]
        text = (f"{shown}\n\nProposed as `ergostat.model-change/{cid}` ({title}): it waits for the judge, then for you "
                f"in the Inbox (or the accept policy). Nothing is written until then.")
        return text, "previewed", {**data, "change": cid}
    text = f"{shown}\n\nNot proposed: {got.get('why') or 'refused'}."
    return text, "failed", {**data, "why": got.get("why"), "change": got.get("id")}


# ---- the AI rung: one call, given the page and the model in words, answering in words or in the program's

def brief() -> str:
    return qd.brief_of(None, AI, "page-assistant.md")


def _ai(a: Ask, chat: Chat, page: str) -> tuple[dict | None, str, float]:
    """The AI rung's answer: a change in the program's words (read and carried out as one asked plainly), and its own
    words; or None and its answer. Its cost too."""
    from ..numbers import modeller, modeller_spend
    model, daily = qd.ai_of(a.spec, AI)
    before = _earlier(a)
    prompt = "\n\n".join([qd.brief_of(a.spec, AI, "page-assistant.md"), "## The page\n\n" + page,
                          "## The model\n\n" + model_words(a.spec),
                          *(["## Earlier in this conversation\n\n" + before] if before else []),
                          "## The owner says\n\n" + a.words, "### you\n"])
    box: list = []
    try:
        held = modeller_spend.held(a.p, PER_CALL, daily, by=AI, keep=False) if daily is not None else None
        if held is not None:
            with held as box:
                r = modeller.call(prompt, model, timeout=SECONDS, budget=PER_CALL)
                box.append({"usd": r.get("usd")})
        else:
            r = modeller.call(prompt, model, timeout=SECONDS, budget=PER_CALL)
    except modeller_spend.Capped as e:
        return None, f"No AI call: {e}", 0.0
    usd = float(r.get("usd") or 0.0)
    if r.get("error"):
        return None, f"The AI call failed: {r['error']}", usd
    text = str(r.get("result") or "").strip()
    d = _json_of(text)
    if d is None:
        return None, text or "(it said nothing)", usd
    if isinstance(d.get("change"), str):
        got = read(d["change"], a.spec)
        why = str(d.get("why") or "").strip()
        if got is None:
            return None, (f"{why}\n\nIt asked for `{d['change']}`, which the program does not read ({FORMS})."
                          if why else f"It asked for `{d['change']}`, which the program does not read."), usd
        return got, why, usd
    if isinstance(d.get("query"), str) and d["query"].strip():
        q = d["query"].strip()
        res = qd.run_query(a.live, a.p, "model", q, a.system, a.window, {})
        said = qd.shown(res).split("\n")[0]
        return None, (f"{str(d.get('why') or '').strip()}\n\n*Exact, run now:* `{q}` answers {said}.\n\n"
                      f"[Draw it here]({query_href(a.system, q)})").strip(), usd
    return None, str(d.get("answer") or text), usd


def _json_of(text: str) -> dict | None:
    for raw in reversed(text.splitlines()):
        raw = raw.strip().strip("`").strip()
        if raw.startswith("{"):
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            if isinstance(d, dict) and ({"answer", "change", "query"} & set(d)):
                return d
    i, j = text.find("{"), text.rfind("}")
    if 0 <= i < j:
        try:
            d = json.loads(text[i:j + 1])
            return d if isinstance(d, dict) and ({"answer", "change", "query"} & set(d)) else None
        except ValueError:
            return None
    return None


def _earlier(a: Ask, most: int = 6) -> str:
    asks = [x for x in asks_of(a.p, a.spec, a.conv) if x["id"] != item_of(a.aid)][-most:]
    return "\n".join(f"- the owner: {x.get('words')}\n  answered ({x.get('state')}): {str(x.get('answer') or '')[:400]}"
                     for x in asks)


# ---- the asks of a conversation, and what became of their changes

def asks_of(p, spec, conv: str | None = None) -> list[dict]:
    from ..spec import items as its
    if MATERIALIZATION not in spec.items:
        return []
    _, got = its.in_states_page(p.events, spec, MATERIALIZATION, where={"conversation": conv} if conv else None, n=200)
    return sorted(({**i.fields, "id": i.id, "state": i.state, "time": i.first} for i in got), key=lambda x: x["time"])


def sync(p, spec, conv: str | None = None) -> int:
    """Each ask whose change was written since it was proposed, ``applied``; one whose change was dismissed, refused or
    let go, ``denied`` (with why). Read where the page asks, so the conversation says what became of each."""
    from ..numbers import proposals as pr
    waiting = [x for x in asks_of(p, spec, conv) if x["state"] == "previewed" and x.get("change")]
    if not waiting:
        return 0
    folds = pr.changes(p)
    n = 0
    for x in waiting:
        st, f = folds.get(x["change"]) or (None, {})
        if st in WRITTEN:
            step(p, x["id"].split("/", 1)[1], "applied", {"by": f.get("by") or f.get("decided_by"), "change": x["change"]})
            n += 1
        elif st in LET_GO:
            step(p, x["id"].split("/", 1)[1], "denied", {"change": x["change"], "why": f.get("why") or st})
            n += 1
    return n


# ---- the page's requests

def get(p, q: dict) -> dict:
    """``GET /api/assistant?conversation=ID``: whether the assistant is in this model (and its AI rung), the session its
    conversation is, and its asks with their states (each change's fate synced first)."""
    spec = getattr(p.model, "spec", None)
    one = lambda k: (q.get(k) or [None])[0]       # noqa: E731
    conv = one("conversation") or ""
    if spec is None or not on(spec):
        return {"on": False, "why": "The assistant is off in this project: assistant: ask turns it on "
                                    "(uses: modelling: with: {assistant: ask})"}
    out = {"on": True, "ai": ai_on(spec), "forms": FORMS,
           "rungs": [{"block": b, "rung": qd.RUNGS[RUNG_OF[b]]} for b in (RULE, AI) if b in spec.blocks]}
    if CONV.match(conv):
        sync(p, spec, conv)
        out.update(conversation=conv, session=session_of(conv),
                   asks=[{k: x.get(k) for k in ("id", "state", "words", "change", "how", "rung", "time", "title")}
                         for x in asks_of(p, spec, conv)])
    return out


def begin(live, p, ask: dict, window: float, by: str = "owner") -> tuple[Ask | None, int, dict]:
    """An ask recorded (an ``ergostat.message`` from the owner to the role's blocks, delivered at once, and an
    ``ergostat.query-ask`` item) and its line put in the conversation: the ``Ask`` to work out (``work``), and the
    answer to give the page now (202), or None and why not (409: the assistant is off; 400: not a request)."""
    from ..messages import deliver
    from ..messages import record as mr
    if not isinstance(ask, dict) or not isinstance(ask.get("text"), str) or not ask["text"].strip():
        return None, 400, {"error": "the request is {text, conversation, context}"}
    conv = str(ask.get("conversation") or "")
    if not CONV.match(conv):
        return None, 400, {"error": "conversation: 6 to 24 lowercase letters and digits"}
    ctx = ask.get("context") if isinstance(ask.get("context"), dict) else {}
    spec = getattr(p.model, "spec", None)
    if spec is None or not on(spec):
        return None, 409, {"error": "The assistant is off in this project: assistant: ask turns it on", "off": True}
    words = ask["text"].strip()[:2000]
    blocks = [b for b in (RULE, AI) if b in spec.blocks]
    msg = mr.received(p, words, by="owner", about=[f"block.{b}" for b in blocks], via="page")
    mid = mr.short(msg["item"])
    deliver.delivered(p, {"id": mr.item_of(mid)}, "live", block=blocks[-1], session=session_of(conv))
    aid = uuid.uuid4().hex[:12]
    sections = [{k: s.get(k) for k in ("section", "heading", "query", "size", "source") if s.get(k) is not None}
                for s in (ctx.get("sections") or []) if isinstance(s, dict)][:40]
    ctx = {"source": str(ctx.get("source") or "model"), "query": str(ctx.get("query") or "")[:4000],
           "system": str(ctx.get("system") or ""), "sections": sections,
           **({"trace": str(ctx["trace"])[:4000]} if isinstance(ctx.get("trace"), str) else {})}
    step(p, aid, "asked", {"words": words, "conversation": conv, "query": ctx["query"] or None, "source": ctx["source"],
                           "system": ctx["system"] or None, "sections": len(sections), "by": by, "message": mid})
    chat = Chat(p, conv, "program", msg["id"])
    if chat.fresh:
        chat.open(words)
    chat.line("user", words)
    a = Ask(live, p, spec, aid, conv, words, ctx, float(ask.get("window") or window), mid)
    return a, 202, {"id": item_of(aid), "conversation": conv, "session": session_of(conv), "message": mid}


def post(live, body: bytes, window: float) -> tuple[int, dict]:
    """``POST /api/assistant/ask`` with ``{text, conversation, context: {source, query, system, sections: [{section,
    heading, query, size}], trace?}}``: the ask recorded (``begin``), and its answer worked out in a thread of its own
    (the page follows the conversation). 202 with ``{id, conversation, session}``; 409 when the assistant is off; 400
    for a request that is not one."""
    from ..webaccess import who
    try:
        ask = json.loads(body or b"null")
    except (ValueError, RecursionError):
        return 400, {"error": "the request is not JSON"}
    a, code, out = begin(live, live.get(), ask, window, who() or "owner")
    if a is not None:
        threading.Thread(target=work, args=(a,), name="ergostat-assistant", daemon=True).start()
    return code, out
