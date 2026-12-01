"""The helpdesk stream (examples/aws-sim/helpdesk_stream.py): customers and their tickets, in their own words, read
against the world's minutes (world.jsonl). Deterministic under a seed, checked by check_streams.py; a world with a bad
deploy makes tickets about what customers saw, linked to its incident and solved once it is resolved; with no world,
a quiet baseline. Standard library, no AI, no sleep."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SIM = Path(__file__).resolve().parents[1] / "examples" / "aws-sim"
START = datetime(2026, 11, 20, 8, tzinfo=timezone.utc).timestamp()      # a Friday, 08:00 UTC: batch's default


def run(*args, cwd):
    return subprocess.run([sys.executable, str(SIM / args[0]), *args[1:]], cwd=cwd, capture_output=True,
                          text=True, timeout=60)


def batch(tmp, *more, days="3"):
    got = run("helpdesk_stream.py", "batch", "--days", days, "--events", "hd.jsonl", "--expected", "hd.json", *more,
              cwd=tmp)
    assert got.returncode == 0, got.stderr
    events = [json.loads(x) for x in (tmp / "hd.jsonl").read_text().splitlines()]
    return events, json.loads((tmp / "hd.json").read_text())


def world(path, bad=(1800, 1840), incident="INC-1042", opened=6):
    """Three days of a world's minutes: checkout, api and search; checkout's errors up for the bad minutes, its
    incident open from a few minutes in until they end."""
    with open(path, "w") as fh:
        for m in range(3 * 24 * 60):
            for svc in ("checkout", "api", "search"):
                err, p95, inc = 0.002, 180, None
                if svc == "checkout" and bad[0] <= m < bad[1]:
                    err, p95, inc = 0.25, 900, (incident if m >= bad[0] + opened else None)
                fh.write(json.dumps({"t": START + m * 60, "service": svc, "rps": 120, "p95_ms": p95,
                                     "error_rate": err, "incident": inc, "deploy": "v1.4.2"}) + "\n")


def by_ticket(events):
    seen, out = set(), {}
    for x in events:
        e = x["data"]
        if e["id"] in seen or "ticket" not in e:
            continue
        seen.add(e["id"])
        out.setdefault(e["ticket"]["id"], []).append(e)
    for v in out.values():
        v.sort(key=lambda e: e["time"])
    return out


def test_a_seed_gives_the_same_stream_and_it_passes_the_checks(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    ea, ta = batch(a, "--seed", "3", days="7")
    eb, tb = batch(b, "--seed", "3", days="7")
    assert ea == eb and ta == tb
    assert {x["event"] for x in ea} == {"helpdesk.webhook", "helpdesk.views"}
    views = [x["data"]["views"] for x in ea if x["event"] == "helpdesk.views"]
    assert any(v["count"] for vs in views for v in vs if v["title"].startswith("Escalated to Engineering"))
    kinds = {x["data"]["type"] for x in ea}
    assert {"organization.created", "user.created", "ticket.created", "ticket.updated", "ticket.comment_added",
            "ticket.satisfaction_rated", "ticket.sla_breached"} <= kinds
    got = run("check_streams.py", "hd.jsonl", cwd=a)
    assert got.returncode == 0 and "0 faults" in got.stdout, got.stdout
    assert "helpdesk:" in got.stdout and "closed" in got.stdout


def test_quiet_baseline_has_only_the_ordinary_tickets(tmp_path):
    events, truth = batch(tmp_path, "--world", "none.jsonl")
    assert truth and all(t["cause"] == "ordinary" and t["incident"] is None for t in truth.values())
    cats = {t["category"] for t in truth.values()}
    assert {"howto", "billing", "feature", "bug", "access"} <= cats
    first = [e for e in (x["data"] for x in events) if e["type"] == "ticket.created"]
    assert len({e["comment"]["body"] for e in first}) >= 0.9 * len(first)        # nearly each in its own words
    assert all(e["ticket"]["sla"]["first_reply_due"] for e in first)


def test_a_bad_deploy_shows_in_the_tickets_linked_to_its_incident(tmp_path):
    world(tmp_path / "world.jsonl")
    events, truth = batch(tmp_path, "--world", "world.jsonl")
    hit = {k: t for k, t in truth.items() if t["cause"] == "outage"}
    assert len(hit) >= 10 and all(t["service"] == "checkout" for t in hit.values())
    assert all(t["incident"] == "INC-1042" for t in hit.values())
    bad_from, bad_to = START + 1800 * 60, START + 1840 * 60
    threads = by_ticket(events)
    for k in hit:
        thread = threads[int(k)]
        made = datetime.fromisoformat(thread[0]["time"].replace("Z", "+00:00")).timestamp()
        assert bad_from <= made <= bad_to + 3 * 3600                  # written in while it failed, or just after
        assert any(w in thread[0]["comment"]["body"].lower() + thread[0]["ticket"]["subject"].lower()
                   for w in ("checkout", "check out", "502", "503", "500", "504", "error", "wrong"))
        linked = [e for e in thread if (e.get("changes") or {}).get("incident")]
        assert linked and linked[0]["changes"]["incident"] == [None, "INC-1042"]
        assert "incident_INC-1042" in thread[-1]["ticket"]["tags"]
    # once the incident is resolved, they are told, and most are solved
    solved = [k for k, t in hit.items() if t["status"] in ("solved", "closed")]
    assert len(solved) >= len(hit) * 0.6
    told = {k for k in solved for e in threads[int(k)] if e["type"] == "ticket.comment_added"
            and e["comment"]["author_role"] == "agent"
            and ("has been resolved" in e["comment"]["body"] or "the fix for checkout" in e["comment"]["body"])}
    assert len(told) >= len(solved) * 0.8
    assert run("check_streams.py", "hd.jsonl", cwd=tmp_path).returncode == 0


def load():
    sys.path.insert(0, str(SIM))
    try:
        spec = importlib.util.spec_from_file_location("helpdesk_stream", SIM / "helpdesk_stream.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.path.remove(str(SIM))


def test_ticked_in_pieces_it_is_the_same_as_at_once(tmp_path):
    mod = load()

    def made(cuts):
        h = mod.Helpdesk(9, 60, START, 48)
        h._args = type("A", (), {"world": str(tmp_path / "none"), "state": None, "scenario": None, "sensor": None})
        out = []
        for c in cuts:
            out += h.advance(c)
        return out

    day = 86400.0
    assert made([day]) == made([day / 3, day / 2, 2 * day / 3, day])


def test_tick_prints_the_backlog_reading_and_never_a_future_time(tmp_path):
    got = run("helpdesk_stream.py", "tick", "--state", "s.json", "--backfill", "1h", "--world", "none.jsonl",
              "--sensor", "unsolved-tickets.helpdesk", cwd=tmp_path)
    assert got.returncode == 0, got.stderr
    lines = [json.loads(x) for x in got.stdout.splitlines()]
    assert lines[-1]["sensor"] == "unsolved-tickets.helpdesk" and lines[-1]["reading"] >= 0
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert all(x["data"]["time"] <= now for x in lines[:-1])
    again = run("helpdesk_stream.py", "tick", "--state", "s.json", "--world", "none.jsonl", cwd=tmp_path)
    assert again.returncode == 0 and len(again.stdout.splitlines()) < len(lines)


def test_a_price_change_brings_billing_questions(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(), b.mkdir()
    _, plain = batch(a, "--world", "none.jsonl", "--scenario", "launch@30d")       # (after the end: none)
    _, priced = batch(b, "--world", "none.jsonl", "--scenario", "price-change@6h")
    billing = lambda t: sum(1 for x in t.values() if x["category"] == "billing")      # noqa: E731
    assert billing(priced) > billing(plain) * 1.5


def test_the_world_s_bad_deploy_brings_tickets_linked_to_its_incident(tmp_path):
    """Across streams: world.py's bad deploy (api failing a quarter of its requests until rolled back) raises its
    error rate, an incident is declared, customers write in about the API, and their tickets are linked to that
    incident and solved once it is resolved."""
    got = run("world.py", "batch", "--days", "2", "--scenario", "none", "--scenario", "bad-deploy@1d",
              "--events", "load.jsonl", cwd=tmp_path)
    assert got.returncode == 0, got.stderr
    rows = [json.loads(x) for x in (tmp_path / "world.jsonl").read_text().splitlines()]
    bad = [r for r in rows if r["service"] == "api" and r["error_rate"] > 0.05]
    incs = {r["incident"] for r in rows if r["service"] == "api" and r["incident"]}
    assert bad and len(incs) == 1
    [inc] = incs
    events, truth = batch(tmp_path, "--world", "world.jsonl", days="2")
    hit = {k: t for k, t in truth.items() if t["cause"] == "outage" and t["service"] == "api"}
    # (another service's minute of trouble may bring its own tickets: a node drained with all its pods on it)
    assert len(hit) >= 5 and all(t["incident"] in (None, inc) for t in truth.values() if t["service"] != "api")
    assert all(t["incident"] == inc for t in hit.values())
    first = min(r["t"] for r in bad)
    threads = by_ticket(events)
    for k in hit:
        made = datetime.fromisoformat(threads[int(k)][0]["time"].replace("Z", "+00:00")).timestamp()
        assert made >= first                                      # after the errors rose, never before
    assert sum(t["status"] in ("solved", "closed") for t in hit.values()) >= len(hit) * 0.6
