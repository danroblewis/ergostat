"""The linker: a note just written is linked to its nearest live notes (BM25 over title and body, the top 3 scoring at
least half the best) and checked against the note template: a title, a topic, at least one source, a body of 40 to
600 characters (one idea, in the researcher's own words). The links it writes are `similar`, an inferred relation,
kept apart from the `links` the researcher wrote (invariant 11)."""

from __future__ import annotations

from kbase import BM25, f, given, ids, items, say

LIVE = {"draft", "leased", "linked", "duplicate"}


def lint(note: dict) -> list[str]:
    problems = []
    body = f(note, "body", "")
    if not f(note, "title"):
        problems.append("no title")
    if not f(note, "topic"):
        problems.append("no topic")
    if not ids(f(note, "sources")):
        problems.append("no source")
    if len(body) > 600:
        problems.append(f"body {len(body)} characters (at most 600: one idea a note)")
    if len(body) < 40:
        problems.append("body under 40 characters")
    return problems


def main() -> None:
    inp = given()
    me = inp.get("item") or {}
    nid = me.get("id")
    notes = [n for n in items("note") if n["state"] in LIVE or n["id"] == nid]
    docs = {n["id"]: f"{f(n, 'title', '')} {f(n, 'title', '')} {f(n, 'body', '')}" for n in notes}
    if nid not in docs:
        docs[nid] = f"{f(me, 'title', '')} {f(me, 'body', '')}"
    bm = BM25(docs)
    ranked = bm.rank(docs[nid], skip={nid})
    top = ranked[0][1] if ranked else 0
    similar = [d for d, s in ranked[:3] if s >= top / 2]
    problems = lint(me)
    say("kb.note.linked", nid, {"similar": similar, "template_ok": not problems, "lint": problems})


if __name__ == "__main__":
    main()
