"""The query catalog's good queries (docs/QUERY-CATALOG.md), asked of the live instances they were judged on.

Skipped unless ERGOSTAT_CATALOG_LIVE=1: it needs arxiv-research, k8s-teams and code-split running (ports 8981, 8978
and 8982, or ERGOSTAT_CATALOG_PORTS=arxiv,k8s,code). It only reads: GET /api/query, one query at a time. Each query
must not error, and one that answered rows when the catalog was made must answer some again, so a regression shows.
"""
from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request

import pytest

LIVE = os.environ.get("ERGOSTAT_CATALOG_LIVE") == "1"
pytestmark = pytest.mark.skipif(not LIVE, reason="set ERGOSTAT_CATALOG_LIVE=1 to ask the live instances")

_ports = os.environ.get("ERGOSTAT_CATALOG_PORTS", "8981,8978,8982").split(",")
PORTS = dict(zip(("arxiv", "k8s", "code"), (int(p) for p in _ports)))
WINDOW = 7 * 86400

# (system, query, answered rows when the catalog was made)
CASES = [
    ('arxiv', 'all | materializations | drop internal | where objects | show name, title, by state, objects, open | as table', True),
    ('k8s', 'all | materializations | drop internal | where objects | show name, title, by state, objects, open | as table', True),
    ('code', 'all | materializations | drop internal | where objects | show name, title, by state, objects, open | as table', True),
    ('arxiv', 'all | drop where internal | count by kind | as table', True),
    ('k8s', 'all | drop where internal | count by kind | as table', True),
    ('code', 'all | drop where internal | count by kind | as table', True),
    ('arxiv', 'all | materialization question | fields | as table', True),
    ('k8s', 'all | materialization contributor | fields | as table', True),
    ('code', 'all | materialization question | fields | as table', True),
    ('arxiv', 'all | materialization question | as schema', True),
    ('k8s', 'all | materialization contributor | as schema', True),
    ('code', 'all | materialization question | as schema', True),
    ('arxiv', 'all | materializations | drop internal | associations | as graph', True),
    ('k8s', 'all | materializations | drop internal | associations | as graph', True),
    ('code', 'all | materializations | drop internal | associations | as graph', True),
    ('arxiv', 'all | materializations | drop internal | associations | as table', True),
    ('k8s', 'all | materializations | drop internal | associations | as table', True),
    ('code', 'all | materializations | drop internal | associations | as table', True),
    ('arxiv', 'all | materialization question | associations | as table', True),
    ('k8s', 'all | materialization contributor | associations | as table', True),
    ('code', 'all | materialization question | associations | as table', True),
    ('arxiv', 'all | materialization question | states | show items now, median stay, p90 stay | as table', True),
    ('k8s', 'all | materialization contributor | states | show items now, median stay, p90 stay | as table', True),
    ('code', 'all | materialization question | states | show items now, median stay, p90 stay | as table', True),
    ('arxiv', 'all | materialization cell | items | show id, its content | first 20 | as table', True),
    ('code', 'all | materialization cell | items | show id, its content | first 20 | as table', True),
    ('arxiv', 'all | materialization question | materializations | show name, title, id pattern, objects, not finished, system, description | as document', True),
    ('k8s', 'all | materialization contributor | materializations | show name, title, id pattern, objects, not finished, system, description | as document', True),
    ('code', 'all | materialization question | materializations | show name, title, id pattern, objects, not finished, system, description | as document', True),
    ('arxiv', 'all | materialization question | definition | as document', True),
    ('k8s', 'all | materialization contributor | definition | as document', True),
    ('code', 'all | materialization question | definition | as document', True),
    ('arxiv', 'all | materialization question | kinds | as table', True),
    ('k8s', 'all | materialization contributor | kinds | as table', True),
    ('code', 'all | materialization question | kinds | as table', True),
    ('arxiv', 'all | systems | show name, goals inside, inside | as table', True),
    ('k8s', 'all | systems | show name, goals inside, inside | as table', False),
    ('code', 'all | systems | show name, goals inside, inside | as table', False),
    ('arxiv', 'all | materializations | drop internal | show name, title, quiet | where quiet | as table', False),
    ('k8s', 'all | materializations | drop internal | show name, title, quiet | where quiet | as table', False),
    ('code', 'all | materializations | drop internal | show name, title, quiet | where quiet | as table', False),
    ('arxiv', 'all | materialization question | writers | as table', True),
    ('k8s', 'all | materialization contributor | writers | as table', True),
    ('code', 'all | materialization question | writers | as table', True),
    ('code', 'all | materialization question | items | lineage | as table', True),
    ('arxiv', 'all | item dropout-llm | items | lineage | show field, value, set by, rung, event, when | as table', True),
    ('k8s', 'all | item deads2k | items | lineage | show field, value, set by, rung, event, when | as table', True),
    ('code', 'all | item question/spec | items | lineage | show field, value, set by, rung, event, when | as table', True),
    ('arxiv', 'all | item dropout-llm | items | writers | as table', True),
    ('k8s', 'all | item deads2k | items | writers | as table', True),
    ('code', 'all | item question/spec | items | writers | as table', True),
    ('arxiv', 'all | item dropout-llm | changes | first 3 | show time, type, field, from, to, by | as table', True),
    ('code', 'all | item question/spec | changes | first 3 | show time, type, field, from, to, by | as table', True),
    ('arxiv', 'all | item dropout-llm | items | spans | first 1 | as table', True),
    ('k8s', 'all | item deads2k | items | spans | first 1 | as table', True),
    ('code', 'all | item question/spec | items | spans | first 1 | as table', True),
    ('arxiv', 'all | block read-paper | made | count by materialization | as table', True),
    ('code', 'all | block propose-splits | made | count by materialization | as table', True),
    ('arxiv', 'all | item dropout-llm | items | readers | as table', True),
    ('k8s', 'all | item deads2k | items | readers | as table', True),
    ('code', 'all | item question/spec | items | readers | as table', True),
    ('arxiv', 'all | materialization question | moved | sum arrived, sum finished by time | as series', True),
    ('k8s', 'all | materialization contributor | moved | sum arrived, sum finished by time | as series', True),
    ('code', 'all | materialization question | moved | sum arrived, sum finished by time | as series', True),
    ('arxiv', 'all | materialization question | moved | first 30 | show time, item, from, to, event | as table', True),
    ('code', 'all | materialization question | moved | first 30 | show time, item, from, to, event | as table', True),
    ('arxiv', 'all | materialization question | moved | where to = answered | show time, item, from | as table', True),
    ('code', 'all | materialization question | moved | where to = answered | show time, item, from | as table', True),
    ('arxiv', 'all | materialization question | events | rate per minute by time, kind | as series', True),
    ('k8s', 'all | materialization contributor | events | rate per minute by time, kind | as series', True),
    ('code', 'all | materialization question | events | rate per minute by time, kind | as series', True),
    ('arxiv', 'all | materialization doc | states | where not finished | show items | as series', True),
    ('k8s', 'all | materialization pr | states | where not finished | show items | as series', True),
    ('code', 'all | materialization module | states | where not finished | show items | as series', True),
    ('arxiv', 'all | since 1d | progress | show goal, state, setpoint, toward | as table', True),
    ('k8s', 'all | since 1d | progress | show goal, state, setpoint, toward | as table', True),
    ('code', 'all | since 1d | progress | show goal, state, setpoint, toward | as table', True),
    ('arxiv', 'all | item dropout-llm | changes | show time, type, field, from, to, by | as table', True),
    ('code', 'all | item question/spec | changes | show time, type, field, from, to, by | as table', True),
    ('arxiv', 'all | item dropout-llm | items | spans | as table', True),
    ('k8s', 'all | item deads2k | items | spans | as table', True),
    ('code', 'all | item question/spec | items | spans | as table', True),
    ('arxiv', 'all | item dropout-llm | items | numbers | as series', True),
    ('k8s', 'all | item deads2k | items | numbers | as series', True),
    ('code', 'all | item question/spec | items | numbers | as series', True),
    ('arxiv', 'all | goals | show name, state, keeps, value, unit, how far, why | as table', True),
    ('k8s', 'all | goals | show name, state, keeps, value, unit, how far, why | as table', True),
    ('code', 'all | goals | show name, state, keeps, value, unit, how far, why | as table', True),
    ('arxiv', 'all | goals | where state = stuck | show name, keeps, value, stuck at, why | as table', False),
    ('k8s', 'all | goals | where state = stuck | show name, keeps, value, stuck at, why | as table', True),
    ('code', 'all | goals | where state = stuck | show name, keeps, value, stuck at, why | as table', True),
    ('arxiv', 'all | goals | attention | where group != waiting | as table', False),
    ('k8s', 'all | goals | attention | where group != waiting | as table', True),
    ('code', 'all | goals | attention | where group != waiting | as table', True),
    ('arxiv', 'all | goal settle | steps | as table', False),
    ('k8s', 'all | goal contested | steps | as table', True),
    ('code', 'all | goal none-contested | steps | as table', True),
    ('arxiv', 'all | goal settle | show root, who acts, how, holds, root evidence | as document', True),
    ('k8s', 'all | goal contested | show root, who acts, how, holds, root evidence | as document', True),
    ('code', 'all | goal none-contested | show root, who acts, how, holds, root evidence | as document', True),
    ('arxiv', 'all | materialization doc | items | where took > 1d | show state, took | sort -took | first 20 | as table', False),
    ('k8s', 'all | materialization pr | items | where took > 1d | show state, took | sort -took | first 20 | as table', False),
    ('code', 'all | materialization module | items | where took > 1d | show state, took | sort -took | first 20 | as table', False),
    ('arxiv', 'all | item dropout-llm | items | blocking | as table', False),
    ('k8s', 'all | item deads2k | items | blocking | as table', True),
    ('code', 'all | item question/spec | items | blocking | as table', True),
    ('arxiv', 'all | item dropout-llm | items | show waiting, next, why, evidence | where waiting | as document', False),
    ('k8s', 'all | item deads2k | items | show waiting, next, why, evidence | where waiting | as document', False),
    ('code', 'all | item question/spec | items | show waiting, next, why, evidence | where waiting | as document', True),
    ('arxiv', 'all | where kind = sensor | show health, failing, last read | where failing | as table', False),
    ('k8s', 'all | where kind = sensor | show health, failing, last read | where failing | as table', False),
    ('code', 'all | where kind = sensor | show health, failing, last read | where failing | as table', False),
    ('arxiv', 'all | blocks | show exception, exception why | where exception | as table', False),
    ('k8s', 'all | blocks | show exception, exception why | where exception | as table', False),
    ('code', 'all | blocks | show exception, exception why | where exception | as table', False),
    ('arxiv', 'all | focus on (all | goals stuck) | as control', False),
    ('k8s', 'all | focus on (all | goals stuck) | as control', True),
    ('code', 'all | focus on (all | goals stuck) | as control', True),
    ('arxiv', 'all | goals stuck | loops | as control', False),
    ('k8s', 'all | goals stuck | loops | as control', True),
    ('code', 'all | goals stuck | loops | as control', True),
    ('arxiv', 'all | item dropout-llm | items | compare | as table', True),
    ('k8s', 'all | item deads2k | items | compare | as table', True),
    ('code', 'all | item question/spec | items | compare | as table', True),
    ('arxiv', 'all | item dropout-llm | items | placed | first 3 | as table', True),
    ('k8s', 'all | item deads2k | items | placed | first 3 | as table', True),
    ('arxiv', 'all | inbox | where state = waiting | sort asked | as decisions', True),
    ('k8s', 'all | inbox | where state = waiting | sort asked | as decisions', True),
    ('code', 'all | inbox | where state = waiting | sort asked | as decisions', True),
    ('arxiv', 'all | materialization question | items | show question, state, leader, runner, margin, gap | sort margin | as table', True),
    ('arxiv', 'all | materialization question | items | where state = contested | show question, leader, runner, margin, docs_seen | as table', True),
    ('arxiv', 'all | materialization hypothesis | items | where question = dropout-llm | show hypothesis, says, tested, inconsistency, leading | sort inconsistency | as table', True),
    ('arxiv', 'all | materialization cell | items | where question = dropout-llm | count by hypothesis, rating | as table', True),
    ('arxiv', 'all | materialization cell | items | where question = dropout-llm and hypothesis = repeated-data | show rating, paper, quote | as table', True),
    ('arxiv', "all | materialization cell | items | where quote ~ '*dropout*' | show question, hypothesis, quote | as table", True),
    ('arxiv', 'all | materialization doc | items | where question = long-context and relevant | show title, published, hits, finding | sort -hits | first 20 | as table', True),
    ('arxiv', 'all | materialization doc | items | count by question, state | as table', True),
    ('arxiv', 'all | materialization lead | items | count by question, state | as table', True),
    ('arxiv', 'all | item dropout-llm | items | follow cells | show id, its content | first 20 | as table', True),
    ('k8s', 'all | materialization contributor | items | where state = contested | show leader, runner, margin, evidence_n | sort margin | first 20 | as table', True),
    ('k8s', 'all | item deads2k | items | show leader, runner, margin, evidence_n, kep_team, prs, keps | as document', True),
    ('k8s', 'all | item deads2k | items | follow memberships | show team, rank, support, inconsistency, cells | sort rank | as table', True),
    ('k8s', 'all | materialization membership | items | where team = sig-node and rank = 1 | show person, support | sort -support | first 20 | as table', True),
    ('k8s', 'all | materialization contributor | items | count by leader | sort -count | as bars', True),
    ('k8s', 'all | materialization area | items | show owner, team | sort owner | as table', True),
    ('code', 'all | materialization question | items | show question, leader, runner_up, margin, state | sort margin | as table', True),
    ('code', 'all | materialization question | items | show leading.says, leading.score, runner_up.score, margin | as table', True),
    ('code', 'all | materialization hypothesis | items | where question = question/spec | show rule, rank, score, inconsistency, says | sort rank | as table', True),
    ('code', 'all | materialization cell | items | where hypothesis = hypothesis/spec/mincut | show module, side, rating | sort side | as table', True),
    ('code', 'all | materialization cell | items | where hypothesis = hypothesis/spec/mincut | count by side, rating | as table', True),
    ('arxiv', 'all | item dropout-llm | items | show id, materialization, name, state, entered, first, latest, last, runs n, cost | as document', True),
    ('k8s', 'all | item deads2k | items | show id, materialization, name, state, entered, first, latest, last, runs n, cost | as document', True),
    ('code', 'all | item question/spec | items | show id, materialization, name, state, entered, first, latest, last, runs n, cost | as document', True),
    ('arxiv', 'all | item dropout-llm | items | fields | as document', True),
    ('k8s', 'all | item deads2k | items | fields | as document', True),
    ('code', 'all | item question/spec | items | fields | as document', True),
    ('arxiv', 'all | item dropout-llm | items | associations | as table', True),
    ('k8s', 'all | item deads2k | items | associations | as table', True),
    ('code', 'all | item question/spec | items | associations | as table', True),
    ('arxiv', 'all | item dropout-llm | items | follow cells | follow of_paper | show title, published | as table', True),
    ('k8s', 'all | item deads2k | items | follow memberships | follow on_team | show id, prs | as table', True),
    ('code', 'all | item question/spec | items | follow candidates | follow cells | count by rating | as table', True),
    ('k8s', "all | materialization pr | items | where area = 'pkg/scheduler' | show author, at, state | sort -at | first 20 | as table", True),
    ('code', 'all | materialization module | items | where lines > 500 | show lines, calls, state | sort -lines | as table', True),
    ('arxiv', 'all | materialization cell | items | show rating, of_paper.title | first 10 | as table', True),
    ('k8s', 'all | materialization pr | items | show author, author.leader | first 10 | as table', True),
    ('arxiv', 'all | materialization question | items | where state = contested | show id, name, state, entered, last | as table', True),
    ('code', 'all | materialization question | items | where state = contested | show id, name, state, entered, last | as table', True),
    ('arxiv', 'all | item dropout-llm | as process', True),
    ('k8s', 'all | item deads2k | as process', True),
    ('code', 'all | item question/spec | as process', True),
    ('k8s', 'all | materialization pr | items | count by area | sort -count | first 15 | as bars', True),
    ('arxiv', 'all | materialization cell | items | count by rating | as bars', True),
    ('code', 'all | materialization cell | items | count by rating | as bars', True),
    ('arxiv', 'all | materialization cell | items | count by rates.hypothesis | as table', True),
    ('arxiv', 'all | materialization question | items | show docs_seen, margin | as points', True),
    ('arxiv', 'all | materialization cell | items | count by question, rating | show question, rating, count | as pivot', True),
    ('code', 'all | materialization cell | items | count by question, rating | show question, rating, count | as pivot', True),
    ('k8s', 'all | materialization contributor | items | count, mean margin, p50 evidence_n by state | as table', True),
    ('k8s', 'all | materialization pr | items | count by author | sort -count | first 10 | as table', True),
    ('arxiv', 'all | blocks ran | show name, runs in window, failed in window, took p50, took p90, cost in window | sort -runs in window | first 8 | as table', True),
    ('code', 'all | blocks ran | show name, runs in window, failed in window, took p50, took p90, cost in window | sort -runs in window | first 8 | as table', True),
    ('arxiv', 'all | as dynamics', True),
    ('k8s', 'all | as dynamics', True),
    ('arxiv', 'all | materialization question | moves | as graph', True),
    ('k8s', 'all | materialization contributor | moves | as graph', True),
    ('code', 'all | materialization question | moves | as graph', True),
    ('arxiv', 'all | goal settle | as control', True),
    ('k8s', 'all | goal contested | as control', True),
    ('code', 'all | goal none-contested | as control', True),
    ('arxiv', 'all | goal settle | parts | as table', True),
    ('k8s', 'all | goal contested | parts | as table', True),
    ('code', 'all | goal none-contested | parts | as table', True),
    ('arxiv', 'all | goal settle | show r, y, u | as series', True),
    ('k8s', 'all | goal contested | show r, y, u | as series', True),
    ('code', 'all | goal none-contested | show r, y, u | as series', True),
    ('arxiv', 'all | loops | as table', True),
    ('k8s', 'all | loops | as table', True),
    ('code', 'all | loops | as table', True),
    ('arxiv', 'all | blocks | drop where internal | show rung, name, runs in window | as pivot', True),
    ('k8s', 'all | blocks | drop where internal | show rung, name, runs in window | as pivot', True),
    ('code', 'all | blocks | drop where internal | show rung, name, runs in window | as pivot', True),
    ('arxiv', 'all | blocks | show name, agent, rung, roles, now, busy, waiting, cost in window | sort agent, name | as table', True),
    ('code', 'all | blocks | show name, agent, rung, roles, now, busy, waiting, cost in window | sort agent, name | as table', True),
    ('arxiv', 'all | block read-paper | show name, rung, agent, agent says, busy, waiting, system, serves, about | as document', True),
    ('code', 'all | block propose-splits | show name, rung, agent, agent says, busy, waiting, system, serves, about | as document', True),
    ('arxiv', 'all | block read-paper | show definition, defined at | as document', True),
    ('code', 'all | block propose-splits | show definition, defined at | as document', True),
    ('arxiv', 'all | block read-paper | runs | as table', True),
    ('k8s', 'all | block rank | runs | as table', True),
    ('code', 'all | block propose-splits | runs | as table', True),
    ('arxiv', 'all | where kind = sensor | drop where internal | show measures, latest, health | as table', True),
    ('k8s', 'all | where kind = sensor | drop where internal | show measures, latest, health | as table', True),
    ('code', 'all | where kind = sensor | drop where internal | show measures, latest, health | as table', True),
    ('arxiv', 'all | blocks | show cost in window, tokens in window, runs in window | sort -cost in window | as table', True),
    ('k8s', 'all | blocks | show cost in window, tokens in window, runs in window | sort -cost in window | as table', True),
    ('code', 'all | blocks | show cost in window, tokens in window, runs in window | sort -cost in window | as table', True),
    ('arxiv', 'all | costs | as series', True),
    ('code', 'all | costs | as series', True),
    ('arxiv', 'all | budgets | show name, spent, cap | as stat', True),
    ('k8s', 'all | budgets | show name, spent, cap | as stat', False),
    ('code', 'all | budgets | show name, spent, cap | as stat', False),
    ('arxiv', 'all | block read-paper | loops | as control', True),
    ('k8s', 'all | block rank | loops | as control', True),
    ('code', 'all | block propose-splits | loops | as control', True),
]


def ask(port: int, text: str) -> dict:
    body = {"queries": [{"id": "a", "source": "model", "text": text}], "since": WINDOW}
    q = base64.urlsafe_b64encode(json.dumps(body).encode()).decode().rstrip("=")
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/query?q={q}", timeout=60) as r:
            got = json.load(r)
    except urllib.error.HTTPError as e:
        got = json.load(e)
    return got.get("results", [got])[0]


def size(res: dict) -> int:
    """How much came back: rows, nodes, series or events, whichever the shape has."""
    nodes = res.get("nodes")
    if nodes is not None and res.get("shape") != "table":
        return len(nodes.get("id", [])) if isinstance(nodes, dict) else len(nodes)
    for key in ("rows", "series", "events"):
        if res.get(key) is not None:
            return len(res[key])
    return 0


@pytest.mark.parametrize("system,query,answered", CASES, ids=[f"{s}: {q}" for s, q, _ in CASES])
def test_catalog_query(system: str, query: str, answered: bool):
    res = ask(PORTS[system], query)
    assert not res.get("error"), res.get("error")
    if answered:
        assert size(res) > 0, f"empty, where the catalog had rows: {query}"
