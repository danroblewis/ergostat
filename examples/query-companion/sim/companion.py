#!/usr/bin/env python3
"""The companion's two valves, each recorded as an event (``ergostat event --add``) on a query's object
(``ergostat.query/SIGNATURE``, ergostat/savedqueries.py): ``companion.py VERB ...``.

- ``name QUERY NAME``: ``query.named``, a short name for a query looked at that nobody named. Refused (exit 1) when
  it has a name already: the owner's name, or one proposed before, is never written over.
- ``propose NAME WHY QUERY [QUERY ...]``: ``query.proposed``, one model query (or a layout of several, a panel each)
  proposed to the owner with why; the page shows it beside the nav bar's queries, to accept or dismiss. Each query is
  read first (the model query's parser); one that cannot be read is refused, and so is one proposed before, kept, dismissed
  or removed (the owner has said what they think of it)."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BY = "companion"


def ergostat() -> list[str]:
    try:
        import ergostat as _  # noqa: F401
        return [sys.executable, "-m", "ergostat"]
    except ImportError:
        found = shutil.which("ergostat")
        if not found:
            sys.exit("companion.py: ergostat is not on PATH (run under uv run, or install it)")
        return [found]


def record(type_: str, item: str, data: dict) -> None:
    subprocess.run([*ergostat(), "-C", str(ROOT), "event", "--add", type_, "--item", item, "--data", json.dumps(data)],
                   check=True, stdout=subprocess.DEVNULL)


def item(id_: str) -> dict | None:
    got = subprocess.run([*ergostat(), "-C", str(ROOT), "item", id_, "--json"], capture_output=True, text=True)
    try:
        d = json.loads(got.stdout)
    except ValueError:
        return None
    return {**(d.get("fields") or {}), "state": d.get("state")} if d.get("state") else None


def answers(text: str) -> str | None:
    """Why a model query cannot be read (None: it can)."""
    from ergostat.modelquery.parse import QueryError, parse
    try:
        parse(text)
    except QueryError as e:
        return str(e)
    return None


def name(query: str, words: str) -> None:
    from ergostat.savedqueries import NAMED_BY_AI, clean_name
    n = clean_name(words)
    it = item(query)
    if not n:
        sys.exit("name: a few words")
    if it is None:
        sys.exit(f"{query}: no such query")
    if it.get("name"):
        sys.exit(f"{query} is named already ({it['name']}): not renamed")
    record(NAMED_BY_AI, query, {"name": n, "named_by": "namer"})
    print(json.dumps({"says": f"named it {n}"}))


def propose(words: str, why: str, texts: list[str]) -> None:
    from ergostat.savedqueries import PANELS, PROPOSED, clean_name, layout_id
    n = clean_name(words)
    texts = [t.strip() for t in texts if t.strip()][:PANELS]
    if not n or not texts:
        sys.exit("propose: a name, why, and a query")
    for t in texts:
        if (bad := answers(t)) is not None:
            sys.exit(f"{t}: cannot be read ({bad})")
    iid = layout_id("model", texts)
    it = item(iid)
    if it is not None and it.get("state") in ("proposed", "saved", "dismissed", "removed"):
        sys.exit(f"{iid} was {it['state']} already: not proposed again")
    record(PROPOSED, iid, {"source": "model", "text": texts[0], "name": n, "why": why.strip()[:300], "proposed_by": BY,
                           **({"panels": [{"source": "model", "text": t} for t in texts]} if len(texts) > 1 else {})})
    print(json.dumps({"says": f"proposed {n}"}))


if __name__ == "__main__":
    verb, *rest = sys.argv[1:] or [""]
    if verb == "name" and len(rest) == 2:
        name(*rest)
    elif verb == "propose" and len(rest) >= 3:
        propose(rest[0], rest[1], rest[2:])
    else:
        sys.exit(__doc__)
