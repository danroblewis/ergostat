"""Write the goldens: ``python -m tests.model_algebra.record [querying|saved|all]`` (with today's engine, in a scratch
ERGOSTAT_HOME: one is made when none is set, never ~/.ergostat).

Each query is answered on two builds of Story 1's fixture, made at different moments; what differs between them (a
run's id, a time) is left out of the golden and named under ``unstable``. Each entry also holds the query in the new
words (``spelling.rewrite``), the rules that rewrote it, the doc's verdict (``migration.verdict``) and whether today's
engine answers the rewrite the same once it is spelled back (``rewrite_today``: ``same``, ``differs: ...`` where the
new words rely on what today's language lacks, the singular's focus, or ``unsupported: ...``).

``python -m tests.model_algebra.record report`` prints the summary: the counts, the queries whose meaning changes,
and the pages that will show less."""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
GOLDENS = HERE / "goldens"


def _home() -> None:
    if not os.environ.get("ERGOSTAT_HOME"):
        os.environ["ERGOSTAT_HOME"] = tempfile.mkdtemp(prefix="algebra-home-")
    assert Path(os.environ["ERGOSTAT_HOME"]).resolve() != (Path.home() / ".ergostat").resolve()


def querying_queries() -> list[tuple[str, str]]:
    """docs/QUERYING.md's queries as tests/test_querying_doc.py reads them: (text, runs|fails)."""
    from tests import test_querying_doc as t
    runs = t.QUERIES + [q for q in t.INLINE if q not in t.QUERIES]
    return [(q, "runs") for q in runs] + [(q, "fails") for q in t.FAILS]


def querying_values(text: str, w) -> dict:
    from .worlds import ENTRY
    return {"item": ENTRY} if "about $item" in text else {}


CLOCKED = ("series",)          # which series have readings in the window depends on when it is read: never golden


_CLOCK = re.compile(r"\(\d\d:\d\d\)")      # a time of day said in words ("stopped (10:09)"): the clock's, never golden


def _stable(a: dict, b: dict) -> tuple[dict, list[str]]:
    keep = {k: v for k, v in a.items() if b.get(k) == v and k not in CLOCKED and not _CLOCK.search(json.dumps(v, default=str))}
    return keep, sorted(k for k in a if k not in keep)


def _round_trip(new: str, today: dict, w, values: dict) -> str:
    from .adapter import outcome
    got = outcome(new, w, values)
    if "unsupported" in got:
        return f"unsupported: {got['unsupported']}"
    diff = sorted(k for k in today if got.get(k) != today[k])
    return "same" if not diff else f"differs: {', '.join(diff)}"


def record(entries: list[dict], values_of) -> list[dict]:
    """Answer each entry's ``query`` on two builds (``values_of(entry, world)``: the page's words); fill ``today``, ``unstable``, ``rewrite``, ``rules``, the verdict
    and ``rewrite_today``."""
    from . import migration, spelling, worlds
    from .adapter import outcome
    w1 = worlds.story1_world(Path(tempfile.mkdtemp(prefix="algebra-a-")))
    w2 = worlds.story1_world(Path(tempfile.mkdtemp(prefix="algebra-b-")))
    for e in entries:
        q = e["query"]
        a = outcome(q, w1, values_of(e, w1), written=True)
        b = outcome(q, w2, values_of(e, w2), written=True)
        e["today"], e["unstable"] = _stable(a, b)
        new, rules = spelling.rewrite(q)
        e["rewrite"], e["rules"] = new, rules
        e.update(migration.verdict(q))
        e["rewrite_today"] = "same" if new == q else _round_trip(new, e["today"], w1, values_of(e, w1))
    return entries


def main(which: str) -> None:
    _home()
    GOLDENS.mkdir(exist_ok=True)
    if which in ("querying", "all"):
        es = [{"query": q, "kind": k} for q, k in querying_queries()]
        record(es, lambda e, w: querying_values(e["query"], w))
        (GOLDENS / "querying.json").write_text(json.dumps(
            {"about": "docs/QUERYING.md's queries on Story 1 (held=True), as today's engine answers them; "
                      "written by python -m tests.model_algebra.record querying", "queries": es},
            indent=1, ensure_ascii=False) + "\n")
    if which in ("saved", "all"):
        from .saved import bind, pages_of, saved
        # (a $slice query is one golden a page it is drawn on: its slice is that page's)
        es = [{"query": q, "sources": src, **({"page": pg} if pg else {})}
              for q, src in saved().items() for pg in (pages_of(src) if "$slice" in q else pages_of(src)[:1])]
        record(es, lambda e, w: bind(e["query"], w.values, e.get("page"), w.p.model.spec))
        (GOLDENS / "saved.json").write_text(json.dumps(
            {"about": "every saved model query (tests/model_algebra/saved.py) on Story 1 (held=True), as today's "
                      "engine answers it, with its rewrite in the new words; written by "
                      "python -m tests.model_algebra.record saved", "queries": es},
            indent=1, ensure_ascii=False) + "\n")


def report() -> None:
    for name in ("querying", "saved"):
        es = json.loads((GOLDENS / f"{name}.json").read_text())["queries"]
        print(f"== {name}: {len(es)} queries")
        print("  verdicts:", dict(Counter(e["verdict"] for e in es)), " expect:", dict(Counter(e["expect"] for e in es)))
        print("  rewritten:", sum(e["rewrite"] != e["query"] for e in es),
              " rewrite today:", dict(Counter(e["rewrite_today"].split(":")[0] for e in es)))
        print("  errors today:", sum("error" in e["today"] for e in es))
        rules = Counter(r for e in es for r in e["rules"])
        for r, n in rules.most_common():
            print(f"    {n:4}  {r}")
        for e in es:
            if e["verdict"] != "keeps":
                print(f"  [{e['expect']}] {e['query']}\n      {e['why']}")
                for s in e.get("sources", [])[:4]:
                    print(f"      at {s}")


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "all"
    if arg == "report":
        report()
    else:
        from tests.conftest import VM_ENV, vm_server       # (a VictoriaMetrics of its own, as the test run has)
        with vm_server(Path(tempfile.mkdtemp(prefix="algebra-vm-"))) as url:
            os.environ[VM_ENV] = os.environ["ERGOSTAT_METRICS_URL"] = url
            main(arg)
