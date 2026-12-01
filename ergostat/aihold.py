"""The AI hold (SPEC §9.1, *The provider's usage limit*): a session that ends on the provider's usage-limit message
("You've hit your weekly limit · resets Nov 25, 3pm (UTC)") holds every AI run of the project until the reset it names.
Claude Code says it as ``subtype: success``, so a run would count it as done; here it is neither done nor failed: the
run ends ``held``, an item it held is given back uncounted (no attempt spent, never a dead letter), and no AI run starts
or takes an item while the hold stands. At the reset it lifts by itself.

The hold is ``<state>/ai_hold.json`` (``{until, why, at, readable}``), written under its lock, never shortened, and
recorded as ``ergostat.ai.held`` about ``ergostat.ai`` when it begins or is extended. A reset time that cannot be read
holds for ``UNREAD_HOLD`` and says so; a hold file that cannot be read holds too, never "no hold". As the factory's
dev/bin/aihold.py does for its own sessions (factory-lessons.md, lesson 6).

It lifts before its reset two ways, each recorded as ``ergostat.ai.resumed`` (``by``, ``why``, the hold it lifted):

- the owner resumes it (``ergostat ai resume``, or the Inbox's *Resume the AI now*): the next AI call tests it, and one
  that meets the limit again records the hold again, as before;
- the engine starts with another sign-in than the one that met the limit. The hold keeps ``sign_in``, a fingerprint of
  the credential (``sign_in()``: a short hash, never the credential: of ``ANTHROPIC_API_KEY``,
  ``ANTHROPIC_AUTH_TOKEN`` and ``CLAUDE_CODE_OAUTH_TOKEN`` as set, else of the Claude CLI's login account, its ids
  from ``.claude.json``, which holds no secret); a hold with none, or a sign-in that cannot be told, stands."""

from __future__ import annotations

import fcntl
import json
import math
import os
import re
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

FILE = "ai_hold.json"
HELD = "ergostat.ai.held"
RESUMED = "ergostat.ai.resumed"
TOKENS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")   # what claude signs in with, if set
ITEM = "ergostat.ai"
SOURCE = "ergostat"
UNREAD_HOLD = 3600.0                   # seconds held when the reset time cannot be read
MOST_DAYS = 8                          # a reset farther off than this is a misreading (a weekly limit's is within 7)
LIMIT = re.compile(r"you(?:'|’| ha)ve hit your [\w -]*limit", re.I)
RESETS = re.compile(r"resets\s+(?:(?P<mon>[A-Za-z]{3})[a-z]*\.?\s+(?P<day>\d{1,2}),?\s+(?:at\s+)?)?"
                    r"(?P<h>\d{1,2})(?::(?P<mi>\d{2}))?\s*(?P<ap>am|pm)?(?:\s*\((?P<tz>[^)\s]+)\))?", re.I)
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def limited(text, anywhere: bool = False) -> bool:
    """Whether ``text`` is the usage-limit message: a session's result that begins with it (never one that only quotes
    it), or, ``anywhere``, a failure's output (Claude Code's own stderr) that holds it."""
    return found(text, anywhere) is not None


def found(text, anywhere: bool = False) -> str | None:
    """The usage-limit message in ``text`` (from where it begins, at most 300 characters), or None (as ``limited``)."""
    text = str(text or "").strip()
    m = LIMIT.search(text) if anywhere else LIMIT.match(text)
    return text[m.start():m.start() + 300] if m else None


def reset_at(text: str, now: float) -> float | None:
    """The reset time the message names; None when it cannot be read (no time, an unknown zone, a date that does not
    exist, or one farther off than MOST_DAYS)."""
    m = RESETS.search(text or "")
    if not m or not (m["ap"] or m["mi"]):
        return None
    try:
        tz = ZoneInfo(m["tz"]) if m["tz"] else datetime.now().astimezone().tzinfo
        h, mi = int(m["h"]), int(m["mi"] or 0)
        h = h % 12 + (12 if m["ap"].lower() == "pm" else 0) if m["ap"] else h
        base = datetime.fromtimestamp(now, tz)
        if m["mon"]:
            at = base.replace(month=MONTHS.index(m["mon"].lower()) + 1, day=int(m["day"]), hour=h, minute=mi,
                              second=0, microsecond=0)
            at = at.replace(year=at.year + 1) if at < base - timedelta(days=1) else at
        else:
            at = base.replace(hour=h, minute=mi, second=0, microsecond=0)
            at = at + timedelta(days=1) if at <= base else at
    except (ValueError, KeyError, OSError):                 # (ZoneInfoNotFoundError is a KeyError; a bad hour, day)
        return None
    return at.timestamp() if at.timestamp() - now <= MOST_DAYS * 86400 else None


def held(state_dir, now: float | None = None) -> dict | None:
    """The hold standing now (``{until, why, ...}``), or None. A file that cannot be read holds for UNREAD_HOLD."""
    now = time.time() if now is None else now
    p = Path(state_dir) / FILE
    try:
        text = p.read_text()
    except FileNotFoundError:
        return None
    except OSError as e:
        return {"until": now + UNREAD_HOLD, "why": f"{FILE} cannot be read ({type(e).__name__}): held"}
    try:
        h = json.loads(text)
        until = float(h["until"])
        if not math.isfinite(until):
            raise ValueError(until)
    except (ValueError, KeyError, TypeError) as e:
        return {"until": now + UNREAD_HOLD, "why": f"{FILE} cannot be read ({type(e).__name__}): held"}
    return {**h, "until": until} if until > now else None


def stamp(t: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t))


def words(h: dict) -> str:
    """The hold in a line: "the AI is held till 2026-11-25 15:00: the provider's usage limit: ..."."""
    return f"the AI is held till {stamp(h['until'])}: {h.get('why') or 'the provider usage limit'}"


def record(state_dir, said: str, events=None, now: float | None = None, **about) -> dict:
    """One hold till the reset ``said`` names (unreadable: UNREAD_HOLD, said so), read and written under its lock; a
    hold standing to a later time is kept (never shortened). ``events``: the record, where ``ergostat.ai.held`` is
    written when the hold begins or is extended (``about``: the block and run that met it)."""
    now = time.time() if now is None else now
    d = Path(state_dir)
    at = reset_at(said, now)
    why = (f"the provider's usage limit: {' '.join(str(said).split())[:200]}" + ("" if at is not None else
           f" (its reset time cannot be read: held {UNREAD_HOLD / 3600:g}h, and looked at again then)"))
    new = {"until": now + UNREAD_HOLD if at is None else at, "why": why, "at": now, "readable": at is not None,
           **({"sign_in": who} if (who := sign_in()) else {}), **{k: v for k, v in about.items() if v}}
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "ai_hold.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            was = held(d, now)
            if was and was["until"] >= new["until"]:
                return was
            tmp = d / f"{FILE}.{os.getpid()}.tmp"
            tmp.write_text(json.dumps(new))
            os.replace(tmp, d / FILE)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
    if events is not None:
        try:
            events.add(HELD, item=ITEM, source=SOURCE, data={**new, **({"was": was["until"]} if was else {})})
        except Exception:                                    # noqa: BLE001  (the hold stands in its file either way)
            pass
    return new


def after(h: dict, now: float | None = None) -> float:
    """Seconds till the hold lifts (at least 1): how long an item given back is put off."""
    return float(max(1, math.ceil(h["until"] - (time.time() if now is None else now))))


def rung_held(spec, b) -> bool:
    """Whether the hold stops this block: an ``ai`` block, or one whose agent is an AI agent."""
    if b is None:
        return False
    if b.type == "ai":
        return True
    a = getattr(spec, "agents", {}).get(b.agent or "")
    return getattr(a, "kind", None) == "ai"


def sign_in(env=None) -> str | None:
    """A fingerprint of the credential the AI signs in with, never the credential: ``env:NAMES:HASH`` (a short hash of
    the tokens of ``TOKENS`` that are set), else ``login:HASH`` (of the Claude CLI's login account and organisation ids
    in ``$CLAUDE_CONFIG_DIR/.claude.json`` or ``~/.claude.json``); None when neither can be read."""
    import hashlib
    env = os.environ if env is None else env
    got = [(k, env[k]) for k in TOKENS if env.get(k)]
    if got:
        h = hashlib.sha256("\0".join(f"{k}={v}" for k, v in got).encode()).hexdigest()[:12]
        return f"env:{'+'.join(k for k, _ in got)}:{h}"
    home = env.get("CLAUDE_CONFIG_DIR")
    for path in ([Path(home) / ".claude.json"] if home else [Path.home() / ".claude.json"]):
        try:
            acct = json.loads(path.read_text()).get("oauthAccount") or {}
        except (OSError, ValueError, AttributeError):
            continue
        ids = [str(acct.get(k) or "") for k in ("accountUuid", "organizationUuid")]
        if any(ids):
            return f"login:{hashlib.sha256(chr(0).join(ids).encode()).hexdigest()[:12]}"
    return None


def resume(state_dir, events=None, by: str = "owner", why: str = "resumed by the owner",
           now: float | None = None) -> dict | None:
    """The hold lifted now (its file removed under its lock), recorded as ``ergostat.ai.resumed`` (``by``, ``why``, the
    hold's ``until`` and ``why``); the hold lifted, or None when none stood. The next AI call tests it: one that meets
    the limit again records the hold again."""
    now = time.time() if now is None else now
    d = Path(state_dir)
    if not (d / FILE).exists():
        return None
    with open(d / "ai_hold.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            was = held(d, now)
            try:
                (d / FILE).unlink()
            except FileNotFoundError:
                pass
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
    if was is None:
        return None
    if events is not None:
        try:
            events.add(RESUMED, item=ITEM, source="ergostat" if by == "ergostat" else "person",
                       data={"by": by, "why": why, "until": was["until"], "held": was.get("why"),
                             **({"sign_in": was["sign_in"]} if was.get("sign_in") else {})})
        except Exception:                                    # noqa: BLE001  (lifted in its file either way)
            pass
    return was


def at_start(state_dir, events=None, env=None) -> dict | None:
    """When the engine starts: a hold that met the limit under another sign-in than this one lifted (recorded, by
    ergostat); the hold lifted, or None. A hold with no ``sign_in``, or a sign-in that cannot be told now, stands."""
    h = held(state_dir)
    if not h or not h.get("sign_in"):
        return None
    now = sign_in(env)
    if now is None or now == h["sign_in"]:
        return None
    return resume(state_dir, events, by="ergostat",
                  why=f"the engine started with another sign-in ({now.split(':')[0]}) than the one that met the limit")
