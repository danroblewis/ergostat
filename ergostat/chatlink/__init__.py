"""Which items a session's words are about: each text of an AI agent's session (the assistant's words, its thinking,
the user's and the owner's messages) given the materialization items it refers to, each with how that was found and how
sure it is. Always inferred, never exact (invariant 11): a tool call's items are known by ids (modelquery/answer.py
``_acted``); what a text is about is read from its words and their context, and can be wrong.

A link is ``{"item", "method", "confidence", "span", "methods"}``: ``span`` the character range ``[start, end)`` in the
text where it is said (none when the whole text is about it, as a call's intent is), ``method`` the method that gave
the most, ``methods`` each method that found it, with its own confidence. The methods, cheapest first:

- ``id``: the item's id written out (``issue/3``);
- ``alias``: a short form of its id (``issue 3``, ``bug #3``, ``#3``; a file's name for a file's path);
- ``protocol``: a resident's protocol line naming it (``{"status": {"item": ...}}``: resident/protocol.py);
- ``name``: its title, name or other field values said again, word for word or in other words (``words.py``),
  weighed by how rare each word is among the items, and by whether it is one of the turn's items;
- ``coref``: a pronoun or a description (``it``, ``this one``, ``that bug``, ``the second one``, ``both``) taken to
  mean the item the text was last about;
- ``cue``: the text written just before a tool call states the call's intent: the call's items (from its arguments'
  ids, or what it acted on);
- ``prior``: the turn's prompt gave it one item only: a text of that turn that names nothing else is about it.

``link`` reads the transcript's events (transcripts.py) as they are recorded, and the items they may name. A narrow-AI
linker (``ai.py``) is one more method, run only when asked and costed; the page never runs it."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field

from .words import COMMON, KIND_WORDS, clauses, segments, stem, stems, tokens

SHOWN = 0.5            # the least confidence a link is given at (the page draws them all)
MOST = 6               # links one text is given at most
NAME_FIELDS = ("title", "name", "subject", "summary", "description", "says", "text", "question")
FIELD_MOST = 300       # characters of a field's value read
ITEMS_MOST = 5000      # items an index holds at most
REF = re.compile(r"^[a-z][\w-]*[./][\w./-]+$")    # a field's value that names another thing (stock.x, issue/3)
CATEGORY = frozenset("topic category type kind severity priority status state origin size area label labels tag tags "
                     "level phase stage queue team".split())   # a field whose value sorts items, never names one
PROSE = ("ergostat.message", "ergostat.remark", "todo")   # kinds that are what someone said (a todo: the agent's own)
SHORT = 60             # characters of a field (not a title) whose words name the item: a person, a topic, a path

# Kinds whose words echo the session's own (a claim is made of the very words of the status line that made it; a run,
# an action, an ask of what the agent wrote): said by id only, never by their words. The owner's messages and remarks,
# queries, goals and every materialization of the model are said by their words too.
ECHO = ("ergostat.claim", "ergostat.run", "ergostat.action", "ergostat.episode", "ergostat.daemon", "ergostat.resident",
        "ergostat.agent", "ergostat.ask", "ergostat.decision", "ergostat.session", "session")
ID = re.compile(r"(?<![\w./-])([a-z][\w.-]*/[\w.@:+-]+(?:/[\w.@:+-]+)*)", re.I)
OWNER_KEY = re.compile(r"^cc-[\w-]+/")          # (a Claude Code session's own key, first in its objects' ids)
RUNNER = frozenset("python python3 py uv run go cargo npm pnpm yarn bun npx node pytest unittest test tests tox nox "
                   "jest vitest mocha rspec phpunit ctest make check mix dotnet deno swift gradle mvn bazel".split())


def target_words(suite: str) -> str:
    """A test command's own words: what it runs (its paths, packages, names), its runner's words and redirections left
    out (``go test ./internal/limiter/ 2>&1``: internal limiter)."""
    words = []
    for w in suite.split():
        if re.fullmatch(r"\d?>&?\d?|2>&1|\d", w) or w.casefold() in RUNNER:
            continue
        w = re.sub(r"(?i)(?:^|(?<=[/_.:]))(?:tests?|specs?)(?:[/_.]|$)", " ", w)   # (test_totals.py: totals)
        w = re.sub(r"\.(?:py|go|rs|js|ts|tsx|jsx|rb)\b", "", w)
        words.append(w.replace("/", " ").replace("::", " ").replace("_", " ").replace(".", " "))
    return " ".join(words)


def command_of(text: str, signed: bool = False) -> str:
    """A test command as compared: its signature (claude_objects.py; ``signed``: it is one already), its redirections
    left out."""
    from ..claude_objects import suite_of
    sig = text if signed else suite_of(text) or ""
    return " ".join(w for w in sig.split() if not re.fullmatch(r"\d?>&?\d?|2>&1", w))


CODE_CMD = re.compile(r"`([^`\n]{3,200})`|\(([^()\n]{3,120})\)|((?:uv run |python3? -m )?(?:pytest|unittest|go test|"
                      r"npm test|npm run test|cargo test|yarn test|pnpm test|make test)\b(?: +(?=\S*[./:=_-])\S+)*)")


@dataclass
class Item:
    id: str
    kind: str
    key: str
    name: str = ""                       # its display name, or its title-like field
    fields: dict = field(default_factory=dict)
    words: dict = field(default_factory=dict)      # stem -> weight (its title's words 1, its other fields' less)
    order: int = 0
    first: float | None = None                     # when it was first seen (a text before that cannot mean it)


class Index:
    """The items a session's words may name, read once: their ids, short forms, and words."""

    def __init__(self, items: list[dict]):
        self.items: dict[str, Item] = {}
        self.alias: dict[str, list[str]] = {}     # a short form, casefolded -> the ids it may mean
        self.suites: dict[str, str] = {}          # a test command item's command, as its field gives it
        self.owners: set[str] = set()             # the sessions whose objects are items (file/OWNER/..., test/OWNER/...)
        self._tests = None
        self._commits = None
        for n, d in enumerate(items[:ITEMS_MOST]):
            iid = str(d.get("id") or "")
            if not iid:
                continue
            kind = str(d.get("kind") or d.get("materialization") or iid.split("/", 1)[0])
            key = iid.split("/", 1)[1] if "/" in iid else iid
            fields = d.get("fields") if isinstance(d.get("fields"), dict) else {}
            name = str(d.get("name") or next((fields[f] for f in NAME_FIELDS if isinstance(fields.get(f), str)
                                              and fields[f].strip()), "") or "")
            if kind == "test" and isinstance(fields.get("suite"), str):   # (a test command: what it runs, its words)
                self.suites[iid] = fields["suite"]
                name = target_words(fields["suite"])
                fields = {k: v for k, v in fields.items() if k != "suite"}
            elif not name and re.search(r"[/.]", key) and not kind.startswith("ergostat."):
                path = OWNER_KEY.sub("", key)              # (a Claude Code session's object: its owner's key left out)
                name = path.replace("/", " / ")
                # (a file, a path: its folders' and its own name's words, not its extension's)
            if kind in ("file", "test", "todo") and key.count("/") >= 1:
                self.owners.add(key.split("/", 1)[0])
            it = Item(iid, kind, key, name[:FIELD_MOST], fields, order=n,
                      first=d.get("first") if isinstance(d.get("first"), (int, float)) else None)
            it.words = {} if kind in ECHO or iid.startswith("session/") else self._words(it)
            self.items[iid] = it
            for a in self._aliases(it):
                self.alias.setdefault(a, [])
                if iid not in self.alias[a]:
                    self.alias[a].append(iid)
        df: dict[str, int] = {}
        for it in self.items.values():
            for w in it.words:
                df[w] = df.get(w, 0) + 1
        n = max(1, len(self.items))
        self.idf = {w: math.log(1 + n / c) for w, c in df.items()}
        self.by_word: dict[str, list[str]] = {}
        for it in self.items.values():
            for w in it.words:
                self.by_word.setdefault(w, []).append(it.id)
        self.holders: dict[str, list[str]] = {}    # a word's items that are not texts (at most two kept: enough)
        for w, ids in self.by_word.items():
            self.holders[w] = [i for i in ids if not self.prose(i)][:2]
        self.own: dict[str, float] = {}            # an item's name's weight: what a full saying of it says
        for it in self.items.values():
            self.own[it.id] = sum(self.idf[w] * x for w, x in it.words.items() if x >= 0.6) or \
                sum(self.idf[w] * x for w, x in it.words.items())

    def tests(self) -> dict:
        """Each test command item's command, as compared (``command_of``)."""
        if self._tests is None:
            self._tests = {i: command_of(str(it.fields.get("suite") or self.suites.get(i) or ""), signed=True)
                           for i, it in self.items.items() if it.kind == "test" and self.suites.get(i)}
        return self._tests

    def commits(self) -> dict:
        """Each commit item's sha (its ``sha`` field, or its key when that is one), at least 7 of its digits."""
        if self._commits is None:
            self._commits = {}
            for i, it in self.items.items():
                if it.kind == "commit":
                    sha = str(it.fields.get("sha") or it.key)
                    if re.fullmatch(r"[0-9a-f]{7,40}", sha):
                        self._commits[i] = sha
        return self._commits

    def prose(self, iid: str) -> bool:
        """An item that is a text (a message, a remark): its words are said again by whoever answers it."""
        it = self.items[iid]
        return it.kind in PROSE or len(it.name or "") > SHORT

    @staticmethod
    def _words(it: Item) -> dict:
        out: dict[str, float] = {}
        if it.name:
            for w in stems(it.name):
                out[w] = 1.0
        if it.kind.startswith("ergostat."):
            return out                            # (its other fields are ergostat's bookkeeping, not its words)
        for k, v in it.fields.items():
            if k.startswith("_") or k in ("state", "transcript", "messages", "history", "lease"):
                continue
            if not isinstance(v, (str, int, float)) or isinstance(v, bool):
                continue                          # (a list, a document: relations and structure, not its words)
            s = str(v)[:FIELD_MOST]
            if k not in NAME_FIELDS and (len(s) > SHORT or REF.search(s)):
                continue                          # (a long text of its own, a result, a reason; or a reference)
            for w in stems(s):
                out.setdefault(w, 0.6 if k in NAME_FIELDS else 0.45)
        return out

    @staticmethod
    def _aliases(it: Item) -> list[str]:
        out = []
        key = it.key
        if key.isdigit() or re.fullmatch(r"[\w-]{1,12}", key):
            kinds = {it.kind.rsplit(".", 1)[-1].casefold()}
            kinds |= set(KIND_WORDS.get(next(iter(kinds)), ()))
            for k in kinds:
                out += [f"{k} {key}", f"{k} #{key}", f"{k}#{key}", f"{k}-{key}", f"{k} no. {key}", f"{k}s {key}"]
            if key.isdigit():
                out.append(f"#{key}")
        if it.kind.startswith("ergostat.") and re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)+", key):
            out.append(key)                               # (a goal's name, bugs-fixed: said as it is written)
        if "/" in key:                                    # (a path: its file's name, when it has one)
            base = key.rsplit("/", 1)[1]
            if "." in base and len(base) > 3:
                out.append(base.casefold())
                out.append("/".join(key.split("/")[-2:]).casefold())
        return out


# ---- the texts of a session

@dataclass
class Text:
    """One text of the session: where it is (its event's index, ``messages`` or ``thinking``, and which), who wrote it,
    its words, its turn, and what came around it."""
    at: int
    where: str
    n: int
    role: str
    text: str
    turn: int
    event: str | None = None
    time: float | None = None
    listed: list = field(default_factory=list)     # the items its turn's prompt gave, in order
    after: list = field(default_factory=list)      # items of the tool calls just after it (before the next text)
    before: list = field(default_factory=list)     # items of the tool calls of its turn before it
    acts: int = 0                                  # tool calls just after it (known even when their items are hidden)
    just: list = field(default_factory=list)       # items of the calls just before it (no text between)
    states: dict = field(default_factory=dict)     # the listed items' states, as its turn's prompt gave them
    history: list = field(default_factory=list)    # every call before it: (turn, verb, items)
    links: list = field(default_factory=list)


def _when(e: dict) -> float | None:
    t = e.get("time") if e.get("time") is not None else e.get("at")
    return float(t) if isinstance(t, (int, float)) else None


def texts_of(evs: list[dict]) -> list[Text]:
    """The session's texts, oldest first, from its ``claude.*`` events (transcripts.py)."""
    out: list[Text] = []
    turn = 0
    for i, e in enumerate(evs):
        t = str(e.get("type") or "")
        d = e.get("data") if isinstance(e.get("data"), dict) else {}
        for n, m in enumerate(d.get("messages") or ()):
            if not isinstance(m, dict) or m.get("meta"):
                continue
            role = "user" if m.get("role") == "user" else "assistant"
            if role == "user":
                turn += 1
            out.append(Text(i, "messages", n, role, str(m.get("text") or ""), turn, e.get("id"), _when(e)))
        for n, m in enumerate(d.get("thinking") or ()):
            if isinstance(m, dict) and str(m.get("text") or "").strip():
                out.append(Text(i, "thinking", n, "thinking", str(m["text"]), max(turn, 1), e.get("id"), _when(e)))
        if t == "claude.tool-use" and not out:
            turn = max(turn, 1)
    return out


def call_items(c: dict, ix: Index) -> list[str]:
    """The items a tool call names in its arguments (an id, or a short form of one), and those it acted on."""
    got: list[str] = []
    for a in c.get("acted") or ():
        if isinstance(a, dict) and a.get("item") in ix.items and a["item"] not in got:
            got.append(a["item"])
    inp = c.get("input")
    if isinstance(inp, dict):                            # (an argument that is an id: the call's item; ids inside a
        for v in inp.values():                           #  reason or a result are only mentioned)
            if isinstance(v, str) and v.strip() in ix.items and v.strip() not in got:
                got.append(v.strip())
    if got:
        return got
    raw = json.dumps(inp, default=str) if inp is not None else str(c.get("input_head") or "")
    for m in ID.finditer(raw):
        if m.group(1) in ix.items and m.group(1) not in got:
            got.append(m.group(1))
    return got


def _verb(name: str) -> str:
    return str(name or "").rsplit("__", 1)[-1].casefold()


def _context(evs: list[dict], texts: list[Text], ix: Index, hide_calls: bool) -> None:
    """Each text's context: its turn's listed items (and their states, as its prompt gave them), the calls just after it
    (none when ``hide_calls``: a natural label's truth), and every call before it (its turn's, and the session's)."""
    calls: list[tuple[int, list[str], str]] = []        # (event index, its items, its verb)
    from .objects import calls_on, owner_of
    objs = calls_on(evs) if owner_of(evs) in ix.owners else {}   # (a Claude Code call's file, test, todos, commit)
    for i, e in enumerate(evs):
        d = e.get("data") if isinstance(e.get("data"), dict) else {}
        for c in d.get("tool_calls") or ():
            if isinstance(c, dict):
                its = call_items(c, ix)
                its += [x for x in objs.get(str(c.get("id")), ()) if x in ix.items and x not in its]
                calls.append((i, its, _verb(c.get("name"))))
    listed: dict[int, list[str]] = {}
    states: dict[int, dict] = {}
    for t in texts:
        if t.role == "user":
            listed[t.turn] = [m.group(1) for m in ID.finditer(t.text) if m.group(1) in ix.items
                              and not m.group(1).startswith("ergostat.message/")]
            states[t.turn] = {m.group(1): m.group(2) for m in LISTED.finditer(t.text) if m.group(1) in ix.items}
    import bisect
    starts = [u.at for u in texts]                      # (each event's turn: the turn of the last text at or before it)
    turn_at = lambda i: texts[bisect.bisect_right(starts, i) - 1].turn if starts and starts[0] <= i else 0  # noqa: E731
    at = [i for i, _, _ in calls]
    history = [(turn_at(i), verb, its) for i, its, verb in calls]
    first = -1
    for k, t in enumerate(texts):
        t.listed = list(dict.fromkeys(listed.get(t.turn, [])))
        t.states = states.get(t.turn, {})
        if t.role == "user":
            first = t.at
            continue
        nxt = next((u.at for u in texts[k + 1:k + 50] if u.role != "thinking" or u.at != t.at), None)
        lo = bisect.bisect_left(at, t.at)
        hi = bisect.bisect_left(at, nxt) if nxt is not None else len(at)
        mine = [calls[j][1] for j in range(lo, hi) if calls[j][0] > t.at or evs[t.at].get("type") == "claude.tool-use"]
        t.acts = len(mine)
        t.before = list(dict.fromkeys(x for j in range(bisect.bisect_right(at, first), lo) for x in calls[j][1]))
        t.history = history[max(0, lo - HISTORY):lo]
        prev = texts[k - 1].at if k else -1              # (the calls between the text before and this one)
        t.just = list(dict.fromkeys(x for j in range(bisect.bisect_right(at, prev), lo) for x in calls[j][1]))
        if not hide_calls:
            t.after = list(dict.fromkeys(x for its in mine for x in its))


TWO = re.compile(r"\b(the two|both|these two|those two|both of the) ([\w-]+(?: [\w-]+)?) (?:problems|issues|bugs|"
                 r"reports|tickets|cases|changes|alerts|jobs|ones|things|requests)\b", re.I)
WEAK = frozenset(("name", "learned", "coref", "prior"))   # methods that read words alone, beside the AI's reading
OUTCOME = re.compile(r"\b(pass(es|ed)?|fail(s|ed|ing)?|green|red|works|broke|errors?|reproduc\w*|ok|clean)\b", re.I)
BOOKKEEPING = ("todo",)  # kinds a call writes down, never runs: what "it passes" cannot be about
RESULT = re.compile(r"\b(pass(es|ed)?|fail(s|ed|ing)?|green|red|works|worked|broke|error|errors|reproduc\w*|"
                    r"expected|got|still|now)\b", re.I)   # (a text saying how what it just ran came out)
CANDIDATES = 40        # items one clause is weighed against at most
HISTORY = 200          # calls before a text it may point back to ("the one I declined earlier")
LISTED = re.compile(r"^- (\S+/\S+) \[([\w-]+)\]", re.M)       # a prompt's item and its state (resident/batch.py)
EARLIER = re.compile(r"\b(?:the one|the \w+|one) (?:that )?I (?:had to |already |just )?(\w+?)(?:ed|d)? "
                     r"(?:earlier|before|last time|previously)\b", re.I)
LAST_TURN = re.compile(r"\b(?:the|that) (?:one|\w+) I (?:handled|worked on|looked at|touched|did) "
                       r"(?:last turn|last round|earlier|before)\b", re.I)
REFNP = re.compile(r"\b(?:the|that|this) (?:[\w'-]+ ){1,3}(?:one|report|bug|issue|ticket|case|change|pr|patch|alert|"
                   r"page|job|run|load|request|item|thing|problem)\b|\b\w+'s (?:[\w-]+ )?(?:one|report|bug|issue|"
                   r"ticket|case|change|pr|patch|alert|job|request|problem)\b", re.I)


# ---- the methods

PRONOUN = re.compile(r"\b(it(?!'s (?:been|time|fine|ok))|(?:this|that)(?= is| was| looks| seems| should| can| needs| one|[.,;:!?)]|$)|this one|that one|the (?:same )?(?:one|report|bug|issue|ticket|item|"
                     r"change|pr|alert|job|page|case|request|query|task|milestone|file)|this (?:report|bug|issue|"
                     r"ticket|item|change|pr|alert|job|page|case|request|query|milestone|file))\b", re.I)
PLURAL = re.compile(r"\b(both|both of them|these two|those two|the two|all of them|each of them)\b", re.I)
ORDINAL = re.compile(r"\b(?:the )?(first|second|third|fourth|fifth|last|other) (?:one|report|bug|issue|ticket|item|"
                     r"change|pr|alert|job|request|query)\b|\bthe (first|second|third|fourth|fifth)(?=\s*[.,;:)]|$)", re.I)
ORDINALS = {"first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4, "last": -1}
# A thing of the session's work said by its kind alone ("the tests", "this file", "the commit"): the latest of that
# kind its calls were on (a Claude Code session's objects, claude_objects.py), as a reader takes "the tests" to mean
# the tests it has been running.
KIND_REF = re.compile(r"\b(?:the|these|those|this|that|its|all|both) (?:(?:full|whole|same|new|failing|existing|"
                      r"remaining|other) )?(tests?|suite|specs?|file|commit|todos?|plan|task list|pull request|pr)\b"
                      r"|\b(?:run(?:ning)?|rerun(?:ning)?) (?:it|them|the \w+ tests?)\b", re.I)
KIND_OF = {"test": "test", "tests": "test", "suite": "test", "spec": "test", "specs": "test", "file": "file",
           "commit": "commit", "todo": "todo", "todos": "todo", "plan": "todo", "task list": "todo",
           "pull request": "pr", "pr": "pr"}


def _ids(text: str, ix: Index) -> list[tuple[str, int, int]]:
    out = []
    for m in ID.finditer(text):
        s = m.group(1).rstrip(".:,;)")
        if s not in ix.items and s[:1].isupper() and s[:1].lower() + s[1:] in ix.items:
            s = s[:1].lower() + s[1:]                     # (Issue/4 at a sentence's start)
        if s in ix.items:
            out.append((s, m.start(1), m.start(1) + len(s)))
    return out


ALIAS = (re.compile(r"(?<![\w/#])([a-z]+ (?:no\. ?)?#?\d+|[a-z]+[#-]\d+)(?![\w/])", re.I),
         re.compile(r"(?<![\w/&])(#\d+)(?![\w/])"),
         re.compile(r"(?<![\w/])([\w.-]+\.[a-z]{1,5}(?:/[\w.-]+)?)(?![\w/])", re.I),
         re.compile(r"(?<![\w/.-])([a-z][a-z0-9]*(?:-[a-z0-9]+)+)(?![\w/-])", re.I))


def _aliases(text: str, ix: Index, near: set[str]) -> list[tuple[str, float, int, int]]:
    out, taken = [], []
    for rx in ALIAS:
        for m in rx.finditer(text):
            if any(a <= m.start(1) < b for a, b in taken):
                continue
            s = re.sub(r"\s+", " ", m.group(1).casefold())
            got = ix.alias.get(s)
            if not got and rx is ALIAS[0] and "#" in s:  # (a word and #number: the number, if it is one item's here)
                num = "#" + re.sub(r"\D", "", s)
                got = [g for g in ix.alias.get(num, ()) if g in near]
                c = 0.6
            else:
                c = 0.7 if s.startswith("#") else 0.9
            if not got:
                continue
            mine = [g for g in got if g in near] or got
            if len(mine) > 1:
                continue                                 # (bug 3 of two kinds: not said)
            if mine[0] not in near:
                c -= 0.15
            out.append((mine[0], c, m.start(1), m.end(1)))
            taken.append((m.start(1), m.end(1)))
    return out


def _commands(text: str, ix: Index) -> list[tuple[str, float, int, int]]:
    """A test command written out (``python3 -m unittest``, `` `go test ./...` ``): the test item that is that command
    (0.9), or, said by its runner alone (`` `go test` ``), the one test item of that runner (0.6)."""
    tests = ix.tests()
    if not tests or "test" not in text.casefold() and "unittest" not in text.casefold() and "spec" not in text:
        return []
    out = []
    for m in CODE_CMD.finditer(text):
        g = next(i for i in (1, 2, 3) if m.group(i))
        cmd = command_of(m.group(g))
        if not cmd:
            continue
        same = [i for i, c in tests.items() if c == cmd]
        if not same:
            from ..claude_objects import runner_of
            same = [i for i, c in tests.items() if runner_of(c) == runner_of(cmd)] if runner_of(cmd) == cmd else []
            c = 0.6
        else:
            c = 0.9
        if len(same) == 1:
            out.append((same[0], c, m.start(g), m.end(g)))
    return out


SHA = re.compile(r"(?<![\w/])([0-9a-f]{7,40})(?![\w/])")


def _shas(text: str, ix: Index) -> list[tuple[str, float, int, int]]:
    """A commit's sha written out, as git shortens it (`` `53c768a` ``): the commit item it begins (0.9)."""
    commits = ix.commits()
    if not commits:
        return []
    out = []
    for m in SHA.finditer(text):
        h = m.group(1)
        if h.isdigit():
            continue
        got = [i for i, sha in commits.items() if sha.startswith(h) or h.startswith(sha)]
        if len(got) == 1:
            out.append((got[0], 0.9, m.start(1), m.end(1)))
    return out


def _protocol(text: str, ix: Index) -> list[tuple[str, int, int]]:
    out = []
    for line in re.finditer(r"[^\n]+", text):
        s = line.group(0).strip()
        if not s.startswith("{"):
            continue
        try:
            obj = json.loads(s)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        for k in ("status", "ask", "claim", "answer"):
            v = obj.get(k)
            if isinstance(v, dict):
                for f in ("item", "about", "on"):
                    if isinstance(v.get(f), str) and v[f] in ix.items:
                        out.append((v[f], line.start(), line.end()))
    return out


def _masked(seg: str, spans) -> str:
    """The sentence with the ids and short forms already read blanked out (their numbers are not words of a title)."""
    for x, y in spans:
        seg = seg[:x] + " " * (y - x) + seg[y:]
    return seg


def _whole(it: Item, w: str) -> bool:
    """Whether ``w`` is the whole of one of the item's short field values (a person's name, a topic, a table)."""
    for k, v in it.fields.items():
        if k in NAME_FIELDS or k in CATEGORY or not isinstance(v, str) or len(v) > 40:
            continue
        got = stems(v)
        if got and got == {w}:
            return True
    return False


COMMON_STEMS = frozenset(stem(w) for w in COMMON)
OWNER_CUE = re.compile(r"\b(your|you asked|you said|you wrote|the owner(?:'s)?|as asked)\b", re.I)


def _by_owner(it: Item) -> bool:
    """An item that is what the owner said (a message, a remark): ``by`` the owner."""
    return str(it.fields.get("by") or "") == "owner" and len(it.name or "") > SHORT // 2


def _names(seg: str, ix: Index, near: set[str], salient: list[str], quiet=frozenset(), when=None,
           known=frozenset()) -> list[tuple]:
    """The items whose words this sentence says: each item's words found, weighed by their rarity, as a share of its
    own words; two items it says equally both lose, the one of the turn's (or the one being talked of) wins. Each with
    the span of the words found (from the first to the last)."""
    toks = tokens(seg)
    if not toks:
        return []
    said = {w for w, _, _ in toks}
    cands: set[str] = set()
    for w in said:
        cands.update(ix.by_word.get(w, ()))
    cands = sorted(cands)                             # (one order every run: ties are broken the same way)
    owners = bool(OWNER_CUE.search(seg))
    refnp = bool(REFNP.search(seg))                   # ("the billing one", "Ana's bug": a phrase that names a thing)
    common = COMMON_STEMS

    def strong_of(hit):
        return [w for w in hit if w not in common and w not in quiet and not w.isdigit()]
    top = math.log(1 + max(1, len(ix.items)))         # (the weight of a word one item alone has)
    scored = []
    for iid in cands:
        it = ix.items[iid]
        if when is not None and it.first is not None and it.first > when + 5:
            continue                     # (not there yet when the text was written)
        own = ix.own[iid]
        hit = [w for w in said if w in it.words]
        weight = {w: ix.idf[w] * it.words[w] * (0.3 if w in common or w in quiet or w.isdigit() else 1.0) for w in hit}
        got = sum(weight.values())
        strong = [w for w in hit if w not in common and w not in quiet and not w.isdigit()]
        unique = [w for w in strong if not [x for x in ix.holders.get(w, ()) if x != iid]]
        if iid not in known and (not strong or (len(hit) < 2 and not (unique or iid in near))):
            continue                     # (one word, said by other items too, none of them in play: chance)
        share = min(1.0, got / own) if own else 0.0
        if len(hit) < 2 and iid in near and any(iid in ix.by_word.get(w, ()) and len(ix.by_word[w]) > 1 for w in strong):
            if any(x in near for w in strong for x in ix.by_word[w] if x != iid):
                continue                 # (one word two items in play have: neither)
        scored.append((iid, share, got, frozenset(hit), unique))
    if not scored:
        return []
    scored.sort(key=lambda x: (-x[2], x[0]))
    scored = scored[:CANDIDATES]                         # (the items a clause says most; the rest said too little)
    quote = {x[0] for x in scored if x[1] >= 0.9 and len(said) >= 6 and len(x[3]) >= 0.9 * len(said)}
    scored = [x for x in scored if x[0] not in quote or x[0] not in known]
    rivals_of = [x for x in scored if x[0] not in quote and not ix.prose(x[0])]
    # (an item that is a text, a message or a remark, quoted or said again: never a rival; its words are the text's)
    out = []
    best = max((x[2] for x in rivals_of if x[0] not in known), default=1.0)
    for iid, share, got, hit, unique in scored:
        if iid in known:
            continue
        hs = hit
        if any(x[0] != iid and hs <= x[3] and (x[0] in known or hs < x[3]) for x in rivals_of):
            continue                                   # (its words are another's, said more fully: that one)
        c = 0.25 + 0.3 * min(1.0, share * 1.5) + 0.35 * min(1.0, got / top / 2.0) + (0.1 if iid in near else -0.1)
        how = "name"
        if unique and ix.prose(iid):                   # (a long text, a message: one rare word of it is not its name)
            unique = []
        if unique:                                     # (a word no other item has: a name, a rare word)
            c = max(c, (0.6 if len(hit) > 1 or refnp else 0.5) if iid in near else 0.5 if refnp else 0.45)
            if any(_whole(ix.items[iid], w) for w in unique):
                c, how = max(c, 0.85 if iid in near else 0.75), "field"   # (its customer, author, table: by name)
        if ix.prose(iid):                              # (a message: its words come back in any answer to it; only
            if owners and _by_owner(ix.items[iid]):     #  "your question", "as the owner asked" point at it)
                c += 0.2
            elif not (len(hit) >= 3 and share >= 0.5):
                c = min(c, 0.4)
        if got < best * 0.999:
            c *= max(0.35, got / best) ** 1.5
        rivals = [x for x in rivals_of if x[0] != iid and x[2] >= got * 0.85]
        if rivals:                                     # (two items said alike: the one in play, else neither much)
            if iid in salient[-2:] or (iid in near and not any(r[0] in near for r in rivals)):
                c *= 0.95
            else:
                c *= 0.6
        if len(hit) < 2 and not unique:                # (one word: a hint, unless it is in play and nothing else is)
            alone = iid in near and not any(r[0] in near for r in rivals) and bool(strong_of(hit))
            c = max(min(c, 0.55), 0.5) if alone and refnp else min(c, 0.45)
        at = [(x, y) for w, x, y in toks if w in hit]
        out.append((iid, min(c, 0.9), (min(x for x, _ in at), max(y for _, y in at)) if at else None, how))
    return [x for x in out if x[1] >= 0.2][:4]


def _values(v) -> list[str]:
    if isinstance(v, dict):
        return [x for k, y in v.items() if k not in ("item", "message", "about", "is") for x in _values(y)]
    if isinstance(v, list):
        return [x for y in v for x in _values(y)]
    return [v] if isinstance(v, str) else []


def _add(found: dict, iid: str, method: str, c: float, span) -> None:
    f = found.setdefault(iid, {"methods": {}, "spans": []})
    if c > f["methods"].get(method, 0.0):
        f["methods"][method] = round(c, 3)
    if span is not None:
        f["spans"].append((int(span[0]), int(span[1]), method, round(c, 3)))


def _spans(f: dict) -> list[list]:
    """Where an item is said in a text, each place once, the surest saying of it kept: ``[start, end, confidence]``."""
    best: dict[tuple, float] = {}
    for a, b, _, c in f["spans"]:
        best[(a, b)] = max(c, best.get((a, b), 0.0))
    out: list[list] = []
    for (a, b), c in sorted(best.items()):
        if out and a < out[-1][1]:                       # (overlapping: one place, the surer)
            if c > out[-1][2]:
                out[-1] = [a, b, c]
            continue
        out.append([a, b, c])
    return out


def _fuse(methods: dict) -> float:
    p = 1.0
    for c in methods.values():
        p *= 1.0 - c
    return 1.0 - p


def _earlier(seg: str, t: Text) -> list[tuple[str, float, int, int]]:
    """A text pointing back across turns: "the one I had to decline earlier" (the item a call of that verb was made for,
    the latest), "the ticket I handled last turn" (the items of the turn before's calls)."""
    out = []
    m = EARLIER.search(seg)
    if m and t.history:
        w = stem(m.group(1).casefold())
        got = [its for _, verb, its in t.history if its and stem(verb.split("-")[0])[:4] == w[:4]]
        if got:
            out += [(got[-1][0], 0.55, m.start(), m.end())]
    m = LAST_TURN.search(seg)
    if m and t.history:
        prev = [its for turn, _, its in t.history if turn == t.turn - 1 and its]
        mine = list(dict.fromkeys(x for its in prev for x in its))
        if mine:
            c = 0.6 if len(mine) == 1 else 0.4 if len(mine) == 2 else 0.3
            out += [(x, c, m.start(), m.end()) for x in mine[-2:]]
    return out


def _tool_words(evs: list[dict]) -> frozenset:
    """The words of the session's tool names (``mcp__actions__backfill``: backfill): what the agent does, said in its
    words, never enough alone to name an item whose title has the word."""
    out = set()
    for e in evs:
        for c in (e.get("data") or {}).get("tool_calls") or () if isinstance(e.get("data"), dict) else ():
            if isinstance(c, dict) and c.get("name"):
                out |= stems(str(c["name"]).rsplit("__", 1)[-1].replace("-", " ").replace("_", " "))
    return frozenset(out)


def link_texts(evs: list[dict], ix: Index, hide_calls: bool = False, skip: tuple = (), extra: dict | None = None,
               ) -> list[Text]:
    """Each text of the session given its links (``Text.links``), its methods in ``skip`` left out. ``extra``: what
    the narrow-AI linker said (``ai.py``), ``{(event, where, n): [item, ...]}``, one method more."""
    texts = texts_of(evs)
    _context(evs, texts, ix, hide_calls)
    quiet = _tool_words(evs)
    salient: list[str] = []                     # items talked of, the latest last (this turn's)
    learned: dict[str, dict] = {}               # the session's own words for an item: those of the text before its call
    handled: set[str] = set()                   # items of this turn a call was made for (said, or known)
    turn = 0
    for t in texts:
        if t.turn != turn:
            turn, salient, handled = t.turn, [], set()
        at_hand = next((i for i in t.listed if i not in handled), None)
        found: dict = {}
        near = set(t.listed) | set(t.after) | set(t.before) | set(salient)
        for a, b in segments(t.text):
            seg = t.text[a:b]
            here: set[str] = set()
            for iid, x, y in _ids(seg, ix):
                if "id" not in skip:
                    _add(found, iid, "id", 0.97, (a + x, a + y))
                    here.add(iid)
            if "protocol" not in skip:
                for iid, x, y in _protocol(seg, ix):
                    _add(found, iid, "protocol", 0.95, (a + x, a + y))
                    here.add(iid)
            said = seg
            if seg.lstrip().startswith("{"):              # (a protocol line: its words are its values', not its keys')
                try:
                    said = " ".join(_values(json.loads(seg)))
                except ValueError:
                    pass
            if "alias" not in skip:
                for iid, c, x, y in _aliases(seg, ix, near):
                    _add(found, iid, "alias", c, (a + x, a + y))
                    here.add(iid)
                for iid, c, x, y in _commands(seg, ix) + _shas(seg, ix):
                    _add(found, iid, "alias", c, (a + x, a + y))
                    here.add(iid)
            if "name" not in skip:
                read = [(x - a, y - a) for f in found.values() for x, y, m, _ in f["spans"]
                        if m in ("id", "alias") and a <= x < b]
                text_ = _masked(seg, read) if said is seg else ID.sub(" ", said)
                got: dict = {}
                for x, y in clauses(text_, 0, len(text_)):
                    for iid, c, sp, how in _names(text_[x:y], ix, near, salient, quiet, t.time, frozenset(here)):
                        if c > got.get(iid, (0,))[0]:
                            got[iid] = (c, (x + sp[0], x + sp[1]) if sp else None, how)
                for iid, (c, sp, how) in got.items():
                    _add(found, iid, how, c, (a + sp[0], a + sp[1]) if sp and said is seg else (a, b))
                    if c >= 0.5:
                        here.add(iid)
            if "coref" not in skip and t.role != "user":
                for iid, c, x, y in _earlier(seg, t):
                    if iid not in here:
                        _add(found, iid, "coref", c, (a + x, a + y))
            if "field" not in skip and t.role != "user" and t.states:
                for st in set(t.states.values()):
                    m = re.search(rf"\b(?:the|that|this) {re.escape(st)} (?:one|\w+)\b", seg, re.I)
                    who = [i for i, v in t.states.items() if v == st]
                    if m and len(who) == 1 and who[0] not in here:
                        _add(found, who[0], "field", 0.6, (a + m.start(), a + m.end()))
                        here.add(who[0])
            if "name" not in skip and (m := TWO.search(seg)):
                ws = stems(m.group(2))
                two = [i for i in (t.listed or near) if ws and ws <= set(ix.items[i].words) if i in ix.items]
                if len(two) == 2:
                    for i in two:
                        _add(found, i, "name", 0.6, (a + m.start(), a + m.end()))
                        here.add(i)
            if "coref" not in skip and t.role != "user":
                for mk in KIND_REF.finditer(seg):
                    kind = KIND_OF.get((mk.group(1) or "test").casefold(), "test")
                    if any(ix.items[i].kind == kind for i in here if i in ix.items):
                        continue                         # (one of that kind said already)
                    last = [x for _, _, its in reversed(t.history) for x in its
                            if x in ix.items and ix.items[x].kind == kind]
                    for iid in list(dict.fromkeys(last))[:2 if kind == "todo" else 1]:
                        _add(found, iid, "coref", 0.55, (a + mk.start(), a + mk.end()))
                        here.add(iid)
            if not here and "coref" not in skip:
                m = ORDINAL.search(seg)
                word = (m.group(1) or m.group(2) or "").casefold() if m else ""
                if m and t.listed and word in ORDINALS:
                    k = ORDINALS[word]
                    if -len(t.listed) <= k < len(t.listed):
                        _add(found, t.listed[k], "coref", 0.6, (a + m.start(), a + m.end()))
                        here.add(t.listed[k])
                elif PLURAL.search(seg) and len(salient) >= 2:
                    for iid in salient[-2:]:
                        _add(found, iid, "coref", 0.45, (a, b))
                elif (mm := PRONOUN.search(seg)) and t.role != "user":
                    mine = [i for i in found if max(found[i]["methods"].values()) >= 0.5]
                    if mine:                             # (said earlier in this text: that one)
                        _add(found, mine[-1], "coref", 0.6, (a + mm.start(), a + mm.end()))
                    elif t.after:                        # (the text before a call: the call's, said by cue)
                        pass
                    elif salient:                        # (the one the last text was about, its call not made yet)
                        _add(found, salient[-1], "coref", 0.55, (a + mm.start(), a + mm.end()))
                    elif t.acts and at_hand:             # (a call follows, its item unknown: the next one waiting)
                        _add(found, at_hand, "coref", 0.5, (a + mm.start(), a + mm.end()))
            def _at(i: str) -> tuple:                    # (in the order the text says them: the last said, last)
                sp = [x for x, _, _, _ in found.get(i, {}).get("spans", ()) if a <= x < b]
                return (max(sp) if sp else b, i)
            salient += [i for i in sorted(here, key=_at) if i not in salient[-1:]]
            salient = [i for n, i in enumerate(salient) if i not in salient[n + 1:]]
        if "learned" not in skip and t.role != "user" and learned:
            mine = {w for w, _, _ in tokens(t.text)} - COMMON_STEMS - quiet
            for iid, ws in learned.items():
                hit = mine & set(ws)
                rare = [w for w in hit if ws[w] == 1 and not any(w in o for j, o in learned.items() if j != iid)]
                if iid not in found and (len(hit) >= 2 and rare or len(rare) >= 2):
                    _add(found, iid, "learned", 0.55, None)   # ("the rounding test", said again of what it named)
        if t.role != "user" and len(t.after) == 1 and not any(i != t.after[0] and max(f["methods"].values()) >= 0.5
                                                               for i, f in found.items()):
            ws = learned.setdefault(t.after[0], {})
            for w, _, _ in tokens(t.text):
                if w not in COMMON_STEMS and w not in quiet and not w.isdigit():
                    ws[w] = ws.get(w, 0) + 1
        if "cue" not in skip and t.role != "user" and t.after:
            strong = {i for i, f in found.items() if max(f["methods"].values()) >= 0.85}
            for iid in t.after[:3]:
                c = 0.85 if (not strong or iid in strong) else 0.75
                if len(t.after) > 1:
                    c -= 0.1
                _add(found, iid, "cue", c, None)
        if extra and "ai" not in skip:
            from .ai import CONFIDENCE, DOUBTED
            said_ai = extra.get((t.event, t.where, t.n))
            if said_ai is not None and DOUBTED < 1:      # (asked: what only the words found, and it did not say, less)
                named = {x[0] if isinstance(x, (list, tuple)) else x for x in said_ai}
                for iid, f in found.items():
                    if iid not in named and set(f["methods"]) <= WEAK:
                        f["methods"] = {m: round(c * DOUBTED, 3) for m, c in f["methods"].items()}
            for x in extra.get((t.event, t.where, t.n)) or ():
                iid, span = (x[0], x[1:3]) if isinstance(x, (list, tuple)) else (x, None)
                if iid in ix.items:
                    _add(found, iid, "ai", CONFIDENCE, span)
        if "prior" not in skip and t.role != "user" and t.listed:
            if not any(max(f["methods"].values()) >= 0.5 for f in found.values()) and t.acts and \
                    (len(t.listed) == 1 or at_hand):
                _add(found, t.listed[0] if len(t.listed) == 1 else at_hand, "prior",
                     0.5 if len(t.listed) == 1 else 0.4, None)
        ran = [i for i in t.just if i in ix.items and ix.items[i].kind not in BOOKKEEPING]
        if "cue" not in skip and t.role != "user" and ran:
            segs = segments(t.text)
            a0, b0 = segs[0] if segs else (0, 0)
            first = OUTCOME.search(t.text[a0:b0]) and not any(a0 <= sp[0] < b0 for f in found.values()
                                                             for sp in f["spans"] if sp[3] >= 0.5)
            alone = RESULT.search(t.text) and not any(max(f["methods"].values()) >= 0.5 for f in found.values())
            if first or alone:                           # ("Both pass now.", "It fails: expected 29.97": what it ran;
                for iid in ran[:2]:                      #  "All 9 tests pass. Committing.": its first sentence)
                    _add(found, iid, "cue", 0.55, (a0, b0) if first and not alone else None)
        if t.role != "user" and t.acts:                  # (a call made: what this text was about is handled)
            done = set(t.after) or {i for i, f in found.items() if max(f["methods"].values()) >= 0.5}
            handled |= done
            salient = list(t.after) if t.after else [i for i in salient if i not in done]
            # (what was just acted on is what "it" means in what comes next: "It fails", "Both pass now")
        links = []
        for iid, f in found.items():
            c = _fuse(f["methods"])
            best = max(f["methods"], key=f["methods"].get)
            spans = _spans(f)
            top = max(spans, key=lambda x: x[2]) if spans else None
            links.append({"item": iid, "method": best, "confidence": round(min(c, 0.99), 2),
                          "span": top[:2] if top else None, "spans": spans, "methods": f["methods"]})
        links.sort(key=lambda x: (-x["confidence"], x["span"][0] if x["span"] else 1 << 30))
        t.links = links
        if t.role == "user":                             # (a prompt's list is no one's last word: nothing salient)
            salient = []
    return texts


def link(evs: list[dict], items: list[dict] | None, least: float = SHOWN, most: int = MOST, ix: "Index | None" = None,
         **kw) -> list[Text]:
    """The session's texts with the links worth showing: at least ``least`` sure, ``most`` a text."""
    texts = link_texts(evs, ix if ix is not None else Index(items or []), **kw)
    for t in texts:
        t.links = [x for x in t.links if x["confidence"] >= least][:most]
    return texts


def annotate(evs: list[dict], items: list[dict], least: float = SHOWN) -> list[dict]:
    """The events with each text given ``refers``: its links (a copy of each event changed; the record's are not)."""
    texts = [t for t in link(evs, items, least) if t.links]
    if not texts:
        return evs
    evs = list(evs)
    by: dict[int, list[Text]] = {}
    for t in texts:
        by.setdefault(t.at, []).append(t)
    for i, ts in by.items():
        e = evs[i]
        d = dict(e.get("data") or {})
        for where in ("messages", "thinking"):
            mine = {t.n: t for t in ts if t.where == where}
            if mine:
                d[where] = [{**m, "refers": [{k: x[k] for k in ("item", "method", "confidence", "span", "spans", "methods")}
                                             for x in mine[n].links]} if n in mine and isinstance(m, dict) else m
                            for n, m in enumerate(d.get(where) or ())]
        evs[i] = {**e, "data": d}
    return evs


# ---- what the transcript answer asks (modelquery/answer.py, through chatnotes.py's ``referred``)

BATCH = re.compile(r"^Turn \d+ of ")                 # a resident's turn prompt (resident/batch.py ``text``)
OWNER_LINE = re.compile(r"^- ergostat\.message/\S+ from .*$", re.M)


def items_of(p) -> list[dict]:
    """The items a session's words may name: every item of the record (its newest ``ITEMS_MOST``), with its name and
    its fields, as the item index has them (spec/items.py ``project``), sessions left out."""
    from ..spec import items as its
    spec = getattr(getattr(p, "model", None), "spec", None)
    if spec is None:
        return []
    out = []
    for i in its.project(p.events, spec)[:ITEMS_MOST]:
        if str(i.id).startswith("session/"):
            continue
        k = spec.items.get(i.kind) if i.kind else None
        out.append({"id": i.id, "kind": i.kind, "first": i.first, "name": its.display_name(k, i),
                    "fields": {f: v for f, v in (i.fields or {}).items() if f not in ("transcript", "messages")}})
    return out


def _owner_spans(text: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in OWNER_LINE.finditer(text)]


CORRECTED = "ergostat.textlink.corrected"   # the owner's word on a link: declared, not inferred (invariant 11)


SAYS = ("right", "wrong", "undo")


def folded(cevs: list[dict]) -> dict:
    """Correction events (``ergostat.textlink.corrected``, oldest first) folded: ``{(event, where, n, item): "right" |
    "wrong"}``, the latest for each text and item; ``says: undo`` takes back the latest one there (by whoever made it,
    so an earlier one stands again). The record stays append-only: an undo is an event too."""
    stacks: dict = {}
    for c in cevs:
        d = c.get("data") if isinstance(c.get("data"), dict) else {}
        if not (d.get("event") and d.get("item") and d.get("says") in SAYS):
            continue
        where, n = ("thinking", d["thinking"]) if isinstance(d.get("thinking"), int) else \
            ("messages", d.get("message") or 0)
        k = (str(d["event"]), where, int(n), str(d["item"]))
        if d["says"] == "undo":
            if stacks.get(k):
                stacks[k].pop()
        else:
            stacks.setdefault(k, []).append(d["says"])
    return {k: v[-1] for k, v in stacks.items() if v}


def corrections(p, evs: list[dict]) -> dict:
    """The owner's corrections of the session's links, the latest for each text and item: ``{(event, where, n, item):
    "right" | "wrong"}``, ``where`` ``messages`` or ``thinking``. Recorded as events about the session (``ergostat event
    --add ergostat.textlink.corrected --item SESSION --data '{"event": ID, "message": N, "item": ITEM, "says":
    "right"|"wrong"}'``; a thinking's ``"thinking": N`` in place of ``message``; README, source d); from the page, the
    margin's ``right`` and ``not this`` (POST /api/textlink/correct, web/textlink_api.py), and ``undo``."""
    sessions = {str(e.get("item")) for e in evs if str(e.get("item") or "").startswith("session/")}
    out: dict = {}
    if p is None:
        return out
    for s in sessions:
        out.update(folded(sorted(p.events.query(n=None, item=s, type=CORRECTED), key=lambda c: c.get("seq") or 0)))
    return out


def judged(evs: list[dict], ix: "Index", fixed: dict, least: float = SHOWN, **kw) -> list[dict]:
    """The owner's corrections (``fixed``, as ``folded`` gives them) set beside what the linker said of the same text
    and item before them: ``{event, where, n, item, says, method, methods, confidence}``, ``method`` the link's method,
    ``methods`` every method that found it, ``confidence`` its confidence; ``method`` none when no method gave it at
    ``least`` (a link the owner added: a miss). The bench's source (d), each method scored by the owner's word."""
    if not fixed:
        return []
    got = {(t.event, t.where, t.n): {x["item"]: x for x in t.links} for t in link(evs, None, least, ix=ix, **kw)}
    out = []
    for (event, where, n, item), says in sorted(fixed.items()):
        x = (got.get((event, where, n)) or {}).get(item)
        out.append({"event": event, "where": where, "n": n, "item": item, "says": says,
                    "method": x["method"] if x else None, "methods": sorted((x or {}).get("methods") or ()),
                    "confidence": x["confidence"] if x else None})
    return out


_CACHE: dict = {}


def index_of(p) -> "Index":
    """The record's items as an index, built once for each state of the record (its last seq)."""
    key = (id(p.events), p.events.last_seq() if hasattr(p.events, "last_seq") else None)
    got = _CACHE.get("index")
    if got is not None and got[0] == key and key[1] is not None:
        return got[1]
    ix = Index(items_of(p))
    _CACHE["index"] = (key, ix)
    return ix


def refers(p, evs: list[dict], items: list[dict] | None = None, least: float = SHOWN) -> dict:
    """``{event id: [{"item", "method", "confidence", "message" | "thinking", "span", "methods"}]}``: what each text of
    the session refers to, at least ``least`` sure (the contract chatnotes.py's ``referred`` reads: ``message`` the
    index of the message in its event's ``messages``; a thinking's links say ``thinking`` instead, ``message`` -1).
    A resident's turn prompt lists its items by id itself: only what the owner's messages in it refer to is given."""
    if not any(str(e.get("type") or "") in ("claude.message", "claude.thinking") for e in evs):
        return {}
    texts = link(evs, None, least, ix=index_of(p) if items is None else Index(items))
    fixed = corrections(p, evs)
    out: dict[str, list] = {}
    for t in texts:
        links = t.links
        if t.role == "user" and BATCH.match(t.text):
            own = _owner_spans(t.text)
            links = [x for x in links if any(a <= s[0] < b for s in x["spans"] for a, b in own)
                     and not str(x["item"]).startswith("ergostat.message/")]
        if fixed:
            said = {k[3]: v for k, v in fixed.items() if k[0] == t.event and k[1] == t.where and k[2] == t.n}
            links = [x for x in links if said.get(x["item"]) != "wrong"]
            for iid, v in said.items():
                if v == "right" and not any(x["item"] == iid for x in links):
                    links.append({"item": iid, "method": "owner", "confidence": 1.0, "span": None, "methods": {}})
            links = [{**x, "method": "owner", "confidence": 1.0} if said.get(x["item"]) == "right" else x
                     for x in links]
        for x in links:
            out.setdefault(t.event, []).append({
                "item": x["item"], "method": x["method"], "confidence": x["confidence"],
                **({"message": t.n} if t.where == "messages" else {"message": -1, "thinking": t.n}),
                "span": x["span"], "methods": x["methods"]})
    return out
