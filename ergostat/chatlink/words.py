"""Words as the linker compares them: a text's tokens (casefolded, a light stem, a few synonyms made one), with their
character spans, so a match can say where in the text it is."""

from __future__ import annotations

import functools
import re

TOKEN = re.compile(r"[^\W_]+(?:['’][a-z]+)?", re.UNICODE)

STOP = frozenset("""
a an the and or but if then else so of to in on at by for with from as is are was were be been being am do does did
done doing have has had having it its it's this that these those there here i me my we our you your he she they them
their his her not no nor can could will would should shall may might must just also only very too more most less
least than such into onto out up down over under again once about above below after before while when where why how
what which who whom whose all any both each few other some own same let let's lets i'll i'm we'll i've ok okay yes
now still yet one ones thing things something anything nothing get got go going make made see look looks looking
need needs want wants say says said like via per new can't don't won't isn't doesn't didn't haven't hasn't wasn't
aren't couldn't shouldn't wouldn't i'd it's that's there's what's let's you're we're they're
""".split())

# Words common in an agent's talk about any work: never enough alone to say which item (a title's "first" or "state").
COMMON = frozenset("""
first last next second third other another check checking checked state turn queue wait waiting handle handled
item items already again take taking think sure right left off pick picking everything work working back well small
obvious straightforward clear real fine good bad done start starting started finish finished open opened close closed
move moving moved keep kept give given show shows shown use used using help need please add let thanks
problem issue issues report reports bug bugs ticket tickets change changes case request requests one same different
look looks seems seem looking note nothing else ready able way part whole while still since until next later soon
""".split())

# Words people use for the same thing (a word: its stand-in). Kept small and general: a domain's own words are its
# items' own, matched as they are written.
SYNONYMS = {
    "signin": "login", "logon": "login",
    "crash": "crash", "crashes": "crash", "crashing": "crash", "crashed": "crash",
    "freezes": "freeze", "frozen": "freeze", "freezing": "freeze", "hang": "freeze", "hangs": "freeze",
    "unresponsive": "freeze",
    "picture": "image", "pictures": "image", "pic": "image", "pics": "image", "photo": "image", "img": "image",
    "images": "image",
    "calendar": "date", "dates": "date", "datepicker": "date",
    "duplicate": "duplicate", "dup": "duplicate", "dupe": "duplicate", "duplicated": "duplicate",
    "charged": "charge", "charges": "charge", "billed": "charge", "invoice": "invoice", "invoices": "invoice",
    "doc": "docs", "documentation": "docs", "document": "docs",
    "slow": "slow", "slowness": "slow", "latency": "slow", "lag": "slow",
    "error": "error", "errors": "error", "failing": "fail", "fails": "fail", "failed": "fail", "failure": "fail",
    "broken": "fail", "breaks": "fail", "break": "fail",
    "lose": "lose", "loses": "lose", "lost": "lose", "losing": "lose", "loss": "lose",
    "overwrite": "overwrite", "overwrites": "overwrite", "overwrote": "overwrite", "clobber": "overwrite",
    "clobbers": "overwrite",
    "pw": "password", "passwd": "password",
    "2fa": "2fa", "mfa": "2fa", "otp": "2fa",
}

# Words that name a kind of item, and the kinds they may name (a word written before a key: "bug 3", "PR 12").
KIND_WORDS = {
    "issue": ("issue", "bug", "report", "ticket"), "bug": ("issue", "bug", "report"), "report": ("issue", "report", "bug"),
    "ticket": ("ticket", "case", "issue"), "case": ("ticket", "case"), "pr": ("change", "pr", "pull"),
    "change": ("change", "pr", "cl"), "cl": ("change", "cl"), "alert": ("alert", "page", "incident"),
    "incident": ("incident", "alert"), "page": ("page", "alert"), "job": ("job", "task"), "milestone": ("milestone",),
}


TRUNC = 6               # a word's stem is at most its first six letters (a truncation stemmer, Paice's n = 6)


@functools.lru_cache(maxsize=65536)
def stem(w: str) -> str:
    w = SYNONYMS.get(w, w)
    if w in SYNONYMS.values() or len(w) <= 3:
        return w
    for end, keep in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")):
        if w.endswith(end) and len(w) - len(end) >= 3 and not w.endswith("ss"):
            w = w[: -len(end)] + keep
            break
    w = SYNONYMS.get(w, w)
    if w in SYNONYMS.values() or w.isdigit():
        return w
    if len(w) > 3 and w.endswith("e"):                 # (paste, pasting, pasted: past)
        w = w[:-1]
    return w[:TRUNC]   # (cancel, cancelling, cancellation: one)


PHRASES = [(re.compile(r"\b(?:log|sign)[- ]?(?:in|on)\b", re.I), "login"), (re.compile(r"\be-mail\b", re.I), "email"),
           (re.compile(r"\bdate[- ]picker\b", re.I), "datepicker"), (re.compile(r"\bauto[- ]save\b", re.I), "autosave")]


def _phrased(text: str) -> str:
    """Two-word names made one word, the text's length kept (so spans still point into the text as written)."""
    for rx, one in PHRASES:
        text = rx.sub(lambda m: one.ljust(len(m.group(0)))[:len(m.group(0))] if len(m.group(0)) >= len(one)
                      else m.group(0), text)
    return text


def tokens(text: str) -> list[tuple[str, int, int]]:
    """Each content word of ``text``: (its stem, start, end). Stop words and single letters left out."""
    out = []
    for m in TOKEN.finditer(_phrased(text or "")):
        w = m.group(0).casefold().replace("’", "'")
        if w.endswith("'s"):
            w = w[:-2]
        if w in STOP or len(w) < 2:
            continue
        out.append((stem(w), m.start(), m.end()))
    return out


def stems(text: str) -> set[str]:
    return {t for t, _, _ in tokens(text)}


SENTENCE = re.compile(r"[^\n.!?;]+(?:[.!?;]+(?=\s|$)|$)|[^\n]+", re.M)


CLAUSE = re.compile(r"[,;:()]|\s(?:and|or|but|whether|while|because|vs\.?|versus|than|as well as|unlike|like|"
                    r"before|after|since|so|which|who)\s", re.I)


def clauses(text: str, a: int, b: int) -> list[tuple[int, int]]:
    """A sentence's clauses (cut at commas and at words that join two things): where one item is usually named."""
    out, i = [], a
    for m in CLAUSE.finditer(text, a, b):
        if text[i:m.start()].strip():
            out.append((i, m.start()))
        i = m.end()
    if text[i:b].strip():
        out.append((i, b))
    return out


def segments(text: str) -> list[tuple[int, int]]:
    """The text's sentences and lines, each (start, end): what one span of a link can cover."""
    out = []
    for line in re.finditer(r"[^\n]+", text or ""):
        s = line.group(0)
        if s.lstrip().startswith("{"):           # (a protocol line: one segment, its dots are not sentence ends)
            out.append((line.start(), line.end()))
            continue
        i = 0
        for m in re.finditer(r"(?<=[.!?])\s+(?=[A-Z0-9(\"'`*\-])", s):
            out.append((line.start() + i, line.start() + m.start()))
            i = m.end()
        out.append((line.start() + i, line.end()))
    return [(a, b) for a, b in out if (text[a:b]).strip()]
