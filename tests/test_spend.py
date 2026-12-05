"""The cost of AI work by line (costs/meter.py, costs/spend.py; docs/proposals/cost-feedback.md): the meter, the rise
rule over a simulated year of daily checks, the learned cap that never ratchets on its own stops, the check's events
from measurements in VictoriaMetrics, the CLI and the model query."""

import json
import math
import random
import statistics
import subprocess
import sys
import textwrap
import time

import pytest

from ergostat import model as mdl
from ergostat.costs import meter, prices, spend
from ergostat.spec import read
from ergostat.store import Project


# ---- the meter

def msg(mid, usage, model="claude-sonnet-5-5", content=None):
    return {"type": "assistant", "message": {"id": mid, "model": model, "usage": usage, "content": content or []}}


def test_the_meter_keeps_each_messages_largest_copy_never_a_sum():
    m = meter.Meter("sonnet")
    full = {"input_tokens": 100, "output_tokens": 2000, "cache_read_input_tokens": 50000}
    m.add(msg("a", {**full, "output_tokens": 1}))          # (Claude Code's first copy: output so far)
    m.add(msg("a", full))                                  # (the last copy, the same message)
    m.add(msg("a", full))                                  # (a third copy, a content block more)
    assert m.total()["output"] == 2000 and m.total()["input"] == 100 and m.total()["cache_read"] == 50000
    want = prices.estimate("claude-sonnet-5-5", {"input": 100, "output": 2000, "cache_read": 50000})
    assert m.usd() == pytest.approx(want)
    m.add(msg("b", full))                                  # a second message: added
    assert m.usd() == pytest.approx(2 * want)


def test_the_meter_prices_one_hour_cache_writes_at_twice_the_input_price():
    m = meter.Meter("sonnet")
    m.add(msg("a", {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 1_000_000,
                    "cache_creation": {"ephemeral_1h_input_tokens": 1_000_000}}))
    i = prices.price_of("sonnet")[0]
    assert m.usd() == pytest.approx(i * 2.0)               # (not 1.25: an hour's writes are dearer)
    five = meter.Meter("sonnet")
    five.add(msg("a", {"cache_creation_input_tokens": 1_000_000}))
    assert five.usd() == pytest.approx(i * 1.25)


def test_the_meter_names_calls_left_without_a_result_and_an_unpriced_model_is_unknown():
    m = meter.Meter("sonnet")
    m.add(msg("a", {"output_tokens": 10}, content=[{"type": "tool_use", "id": "t1", "name": "mcp__actions__merge"}]))
    m.add(msg("b", {"output_tokens": 10}, content=[{"type": "tool_use", "id": "t2", "name": "mcp__actions__reply"}]))
    m.add({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1"}]}})
    assert m.pending() == ["mcp__actions__reply"]
    u = meter.Meter("fake")
    u.add(msg("a", {"output_tokens": 10}, model="fake"))
    assert u.usd() is None
    assert meter.Meter("fake").usd() == 0.0


# ---- the rise rule, simulated

DAY = spend.DAY
MU = math.log(0.04)


def simulate(rng, days, per_week, drift_wk=0.0, sess_sigma=0.0, sess_len=7, sigma=1.0):
    """Costs as a line's turns, one session at a time (each its own effect for ``sess_len`` days), log-normal around a
    median that drifts by ``drift_wk`` (log) a week."""
    out, eff, sid = [], 0.0, 0
    for d in range(days):
        if d % sess_len == 0:
            eff, sid = (rng.gauss(0, sess_sigma) if sess_sigma else 0.0), sid + 1
        lam, k, p = math.exp(-per_week / 7), 0, 1.0
        while True:                                           # (a Poisson count of the day's turns)
            p *= rng.random()
            if p < lam:
                break
            k += 1
        for _ in range(k):
            t = d * DAY + rng.random() * DAY
            price = math.exp(rng.gauss(MU + drift_wk * d / 7 + eff, sigma))
            out.append({"t": t, "price": price, "session": float(sid), "stopped": None})
    return sorted(out, key=lambda c: c["t"])


def first_rise(costs, days):
    """Daily checks as the engine makes them: the reference fixed once, then each day's test; rising when it held
    on each of the last HOLD days. Returns the first day rising, or None."""
    import bisect
    ts = [c["t"] for c in costs]
    ref, held = None, 0
    for d in range(spend.REF_DAYS, days):
        now = d * DAY
        if ref is None:
            base = costs[bisect.bisect_left(ts, now - spend.REF_DAYS * DAY):bisect.bisect_right(ts, now)]
            if len(base) >= spend.LEAST:
                ref = statistics.median(c["price"] for c in base)
            continue
        got = spend.test(costs[bisect.bisect_left(ts, now - spend.WIDEST * DAY):bisect.bisect_right(ts, now)], ref, now)
        held = held + 1 if got and got["holds"] else 0
        if held >= spend.HOLD:
            return d
    return None


@pytest.mark.slow
def test_a_year_of_daily_checks_on_unchanged_work_rarely_says_a_rise():
    """Review B's case: turns of one session are alike (a session effect), so a test on turns false-alarms. On
    session-days with the 14-day hold: a year of daily checks of unchanged work, 140 turns a week."""
    rng = random.Random(20261205)
    days = spend.REF_DAYS + 365
    iid = sum(first_rise(simulate(rng, days, 140), days) is not None for _ in range(30))
    mild = sum(first_rise(simulate(rng, days, 140, sess_sigma=0.2), days) is not None for _ in range(60))
    few = sum(first_rise(simulate(rng, days, 30, sess_sigma=0.2), days) is not None for _ in range(30))
    assert iid == 0, iid                      # independent turns: none of 30 lines in a year
    # week-long sessions, each ±20% (σ_s 0.2), one at a time: 2 to 10% of lines say a rise once in a year (measured
    # over 180 lines: 1.7%; a reference learned from four sessions is itself off by about 10%). At σ_s 0.3, 17 to 22%;
    # a 21-day hold would make those 0.6% and 8%, three weeks later (docs/proposals/cost-feedback.md section 4).
    assert mild <= 6, mild
    assert few <= 3, few


@pytest.mark.slow
def test_a_rise_of_five_percent_a_week_is_caught():
    """The owner's case: the same work slowly costing more. A sliding baseline never sees it; the fixed reference
    does, within half a year, at 140 and at 30 turns a week."""
    rng = random.Random(7)
    days = spend.REF_DAYS + 7 * 30
    weeks = []
    for per_week in (140, 140, 140, 30, 30):
        d = first_rise(simulate(rng, days, per_week, drift_wk=math.log(1.05), sess_sigma=0.3), days)
        assert d is not None, per_week
        weeks.append((d - spend.REF_DAYS) / 7)
    assert max(weeks) <= 26, weeks             # (×1.6 by week 10, ×3.4 by week 25)


def test_one_expensive_session_is_not_a_rise_and_the_sign_test():
    costs = [{"t": d * DAY + 1, "price": 0.04, "session": float(d // 7), "stopped": None}
             for d in range(40) for _ in range(5)]
    costs += [{"t": 39 * DAY + 2 + i, "price": 5.0, "session": 99.0, "stopped": None} for i in range(10)]
    t = spend.test(costs, 0.04, 40 * DAY)
    assert t is not None and not t["holds"]
    assert spend.sign_p(10, 10) == pytest.approx(1 / 1024) and spend.sign_p(10, 0) == 1.0


def test_a_thin_line_is_compared_over_a_wider_window():
    costs = [{"t": d * DAY + 1, "price": 0.10, "session": float(d), "stopped": None} for d in range(0, 28, 2)
             for _ in range(3)]                       # 3 turns every other day: 42 in 28 days, 21 in 14
    got, days = spend.window([dict(c) for c in costs], 28 * DAY)
    assert days > 7 and len(got) >= spend.LEAST


# ---- the learned cap

def test_the_cap_leaves_out_stopped_turns_and_never_ratchets():
    now = 100 * DAY
    fb = {"k": 3.0, "floor": 0.25, "least": 30}
    base = [{"t": now - i * 3600, "price": 0.10, "stopped": None} for i in range(60)]
    cap, how = spend.next_cap(base, None, fb, 5.0, now)
    assert cap == pytest.approx(0.30) and how["n"] == 60
    runaway = base + [{"t": now - i * 600, "price": 0.30, "stopped": "cap"} for i in range(40)]   # stopped at it
    again, _ = spend.next_cap(runaway, cap, fb, 5.0, now)
    assert again == pytest.approx(0.30)                  # its own stops are not in its p95
    grew = [{"t": now - i * 3600, "price": 1.0, "stopped": None} for i in range(60)]   # the work grew
    up, how = spend.next_cap(grew, cap, fb, 5.0, now)
    assert up == pytest.approx(0.45) and how["limited"]    # ×1.5 at most from 0.30
    top, _ = spend.next_cap(grew, None, fb, 2.0, now)
    assert top == 2.0                                      # never above the backstop
    low, _ = spend.next_cap([{"t": now - i, "price": 0.001, "stopped": None} for i in range(60)], None, fb, 5.0, now)
    assert low == 0.25                                     # never below the floor
    assert spend.next_cap(base[:10], None, fb, 5.0, now)[0] is None       # learning: the backstop alone


# ---- the check, from measurements

MODEL = """
name: t
projections:
  ticket:
    query: key.startswith('ticket/')
    fields:
      state: {values: [open, resolved]}
      topic: {values: [login, billing]}
    events:
      opened: {when: type == 'ticket.opened', '...': data, state: set('open')}
blocks:
  desk:
    type: ai
    prompt: You answer tickets.
    model: sonnet
    resident: {items: {projection: ticket, states: [open]}, sessions: {by: topic}}
    on: {event: [ticket.opened], emits: []}
    tools: []
@BUDGET@
"""


def project(tmp_path, budget="budget: {daily: 20, max-cost: 2}") -> Project:
    root = tmp_path / "m"
    root.mkdir(parents=True, exist_ok=True)
    (root / "ergostat.yaml").write_text(textwrap.dedent(MODEL).replace("@BUDGET@", budget))
    return Project(mdl.load(root))


def history(p, line, start, days, per_day, cost, rise_from=None, rise=1.0, stopped_last=0):
    """``days`` of turns written as the wrapper writes them, ``per_day`` a day in sessions of a week, each turn's
    tokens priced at ``cost`` (sonnet) — times ``rise`` from day ``rise_from`` on."""
    i_price = prices.price_of("sonnet")[1]
    for d in range(days):
        for k in range(per_day):
            c = cost * (rise if rise_from is not None and d >= rise_from else 1.0) * (1 + 0.05 * ((k % 5) - 2))
            out = int(c / i_price * 1e6)
            at = start + d * DAY + k * 600 + 60
            stopped = "cap" if d == days - 1 and k < stopped_last else None
            spend.record(p, "desk", line, "claude-sonnet-5-5", c, {"output": out}, 1, f"session/desk-{line}-{d // 7}",
                         stopped, at)


def test_the_check_learns_a_reference_then_says_a_rise_in_words(tmp_path):
    p = project(tmp_path)
    now = time.time()
    start = now - 60 * DAY
    history(p, "login", start, 60, 4, 0.04, rise_from=30, rise=2.5)
    history(p, "billing", start, 60, 4, 0.02)
    got = {x["line"]: x for x in spend.check(p, p.model.spec, now=start + 29 * DAY + 3600, force=True)}
    assert got["login"]["state"] == "steady" and got["billing"]["state"] == "steady"
    learned = p.events.query(n=None, type=spend.LEARNED)
    assert {e["item"] for e in learned} == {"ergostat.spend/desk/login", "ergostat.spend/desk/billing"}
    assert json.dumps(learned[0]["data"]).count("reference")
    got = {x["line"]: x for x in spend.check(p, p.model.spec, now=now, force=True)}
    assert got["login"]["state"] == "rising" and got["billing"]["state"] == "steady"
    rose = p.events.query(n=None, type=spend.ROSE)
    assert [e["item"] for e in rose] == ["ergostat.spend/desk/login"]
    w = rose[0]["data"]["words"]
    assert w.startswith("login (desk): $0.098 a turn over the last 14 days at today's prices, $0.039 when learned"), w
    assert "14 of 14 session-days above it, for 14 days. Output a turn 10k tokens, 4k tokens when learned" in w
    assert spend.check(p, p.model.spec, now=now + 60, force=True)          # once: no second rose
    assert len(p.events.query(n=None, type=spend.ROSE)) == 1
    lines, warn, short = spend.block_words(p, p.model.spec, "desk")
    assert warn and short == "costs more: 2.5× a turn (login)" and lines[0].startswith("login (desk)")


def test_a_price_change_is_never_a_rise_and_the_owner_rebases(tmp_path, monkeypatch):
    p = project(tmp_path)
    now = time.time()
    start = now - 60 * DAY
    history(p, "login", start, 60, 4, 0.04)
    spend.check(p, p.model.spec, now=start + 29 * DAY + 3600, force=True)
    monkeypatch.setitem(prices.PRICES, "claude-sonnet-5-5", (4.0, 20.0, 0.20))      # every price doubled
    assert spend.check(p, p.model.spec, now=now, force=True)[0]["state"] == "steady"
    assert not p.events.query(n=None, type=spend.ROSE)
    spend.rebase(p, p.model.spec, "desk", "login")
    assert spend.items(p, p.model.spec)[0].state == "learning"


def test_stops_are_said_when_three_in_a_week_and_the_cap_is_learned_with_feedback(tmp_path):
    p = project(tmp_path, "budget: {daily: 20, max-cost: 2, feedback: on}")
    assert spend.feedback(p.model.spec) == {"k": 3.0, "floor": 0.25, "least": 30}
    now = time.time()
    history(p, "login", now - 30 * DAY, 30, 4, 0.20, stopped_last=3)
    spend.check(p, p.model.spec, now=now, force=True)
    it = spend.items(p, p.model.spec)[0]
    assert it.fields["stopping"] and it.fields["stops"] == 3 and spend.noticed(it)
    assert spend.learned_cap(p, p.model.spec, "desk", "login") == pytest.approx(0.63, abs=0.02)   # 3 × p95 0.21
    assert spend.turn_cap(p, p.model.spec, "desk", "login", 0.5) == 0.5          # its share, when smaller
    assert "capped at $0.6" in spend.words_of(it)


@pytest.mark.parametrize("value, says", [
    ("{k: 50}", "budget.feedback.k: out of bounds"),
    ("{floor: 3}", "budget.feedback.floor: out of bounds"),
    ("{least: 2.5}", "budget.feedback.least: a whole number"),
    ("{bogus: 1}", "unknown key"),
    ("maybe", "budget.feedback: on, off"),
])
def test_feedback_mistakes_are_said(tmp_path, value, says):
    root = tmp_path / "m"
    root.mkdir()
    (root / "ergostat.yaml").write_text(textwrap.dedent(MODEL).replace(
        "@BUDGET@", f"budget: {{daily: 20, max-cost: 2, feedback: {value}}}"))
    _, probs = read(root / "ergostat.yaml")
    assert any(says in x.message for x in probs if x.level == "error"), [x.message for x in probs]


def test_a_run_reserves_its_learned_cap_only_with_feedback_on(tmp_path):
    from ergostat.costs import budget
    from types import SimpleNamespace
    p = project(tmp_path, "budget: {daily: 20, max-cost: 2, feedback: {least: 10}}")
    b = SimpleNamespace(name="drafter", type="ai", agent=None, resident=None)
    assert budget.reserve_of(p.model.spec, b, p) == 2.0
    p.events.add(spend.CAP, item=spend.item_id("drafter"), source="ergostat",
                 data={"block": "drafter", "line": "", "cap": 0.3})
    assert budget.reserve_of(p.model.spec, b, p) == 0.3
    off = project(tmp_path / "off")
    off.events.add(spend.CAP, item=spend.item_id("drafter"), source="ergostat",
                   data={"block": "drafter", "line": "", "cap": 0.3})
    assert budget.reserve_of(off.model.spec, b, off) == 2.0


def test_the_cli_says_each_line(tmp_path):
    p = project(tmp_path)
    now = time.time()
    history(p, "login", now - 60 * DAY, 30, 4, 0.04)
    history(p, "login", now - 30 * DAY, 30, 4, 0.10)
    spend.check(p, p.model.spec, now=now - 30 * DAY, force=True)
    root = p.model.spec.root
    got = subprocess.run([sys.executable, "-m", "ergostat", "-C", str(root), "cost", "--check"], capture_output=True,
                         text=True, timeout=120)
    assert got.returncode == 0, got.stderr
    assert "login (desk)" in got.stdout and "rising" in got.stdout, got.stdout
    js = json.loads(subprocess.run([sys.executable, "-m", "ergostat", "-C", str(root), "cost", "--json"],
                                   capture_output=True, text=True, timeout=120).stdout)
    assert js["lines"][0]["state"] == "rising" and js["lines"][0]["ratio"] == pytest.approx(2.5, abs=0.2)


def test_the_model_query_says_a_block_whose_line_rises(tmp_path):
    from ergostat.modelquery.answer import answer
    from ergostat.web.server import Live
    p = project(tmp_path)
    now = time.time()
    history(p, "login", now - 60 * DAY, 30, 4, 0.04)
    history(p, "login", now - 30 * DAY, 30, 4, 0.10)
    spend.check(p, p.model.spec, now=now - 30 * DAY, force=True)
    spend.check(p, p.model.spec, now=now, force=True)
    got = answer(Live(p), p, "all | where kind = block and name = desk | show cost by line, cost by line warn | as table",
                 {}, now - 3600, now + 5, 60, time.monotonic() + 20, False)
    assert not got.get("error"), got
    row = dict(zip([c["name"] for c in got["columns"]], got["rows"][0]))
    assert row["cost by line warn"] is True and row["cost by line"][0].startswith("login (desk): $0.098 a turn")
