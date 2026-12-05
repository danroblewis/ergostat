"""A turn's meter (docs/proposals/cost-feedback.md section 3): what a Claude Code turn has spent so far, from the
``assistant`` messages it streams, priced with ``prices.py``, so a turn can be stopped at its cap while it runs and a
turn that dies is still recorded at what it spent.

- **Per message, the largest copy.** Claude Code's stream repeats a message's usage on each of its content blocks,
  the early copies with partial output tokens: each field is kept at the largest value seen for that message id (the
  last copy's), never summed across copies. A message with no id is counted on its own.
- **Priced by its own model** (``message.model``, else the session's): input, output, cache reads, cache writes (1.25
  times the input price) and of those the writes kept an hour (``cache_creation.ephemeral_1h_input_tokens``, twice
  it). A model with no price leaves the cost unknown (``usd`` None): nothing can be stopped on it.
- **Tool calls left without a result** (``pending``): each ``tool_use`` of an assistant message whose ``tool_result``
  has not come back in a ``user`` message, so a turn stopped mid-call can say which call it left."""

from __future__ import annotations

from . import ai, prices

FIELDS = ai.ALL                  # input, output, cache_read, cache_write, cache_write_1h


class Meter:
    def __init__(self, model: str | None = None):
        self.model = model
        self.messages: dict[str, tuple[str | None, dict]] = {}   # message id → (its model, its tokens: each the largest)
        self.calls: dict[str, str] = {}                           # tool_use id → its tool's name, while it has no result
        self._anon = 0

    def add(self, d: dict) -> None:
        """One line of the stream: an assistant message's usage and tool calls, a user message's tool results."""
        if not isinstance(d, dict):
            return
        m = d.get("message") if isinstance(d.get("message"), dict) else {}
        if d.get("type") == "assistant":
            u = m.get("usage")
            if isinstance(u, dict):
                mid = m.get("id") if isinstance(m.get("id"), str) and m.get("id") else None
                if mid is None:
                    self._anon += 1
                    mid = f"#{self._anon}"
                got = ai.tokens_of(u)
                was = self.messages.get(mid)
                toks = {k: max(int(got.get(k) or 0), int((was[1] if was else {}).get(k) or 0)) for k in FIELDS}
                self.messages[mid] = (m.get("model") if isinstance(m.get("model"), str) else None) or \
                    (was[0] if was else None), toks
            for c in m.get("content") or [] if isinstance(m.get("content"), list) else []:
                if isinstance(c, dict) and c.get("type") == "tool_use" and isinstance(c.get("id"), str):
                    self.calls[c["id"]] = str(c.get("name") or "a tool")
        elif d.get("type") == "user":
            for c in m.get("content") or [] if isinstance(m.get("content"), list) else []:
                if isinstance(c, dict) and c.get("type") == "tool_result":
                    self.calls.pop(str(c.get("tool_use_id")), None)

    def tokens(self) -> dict[str, dict]:
        """Its tokens by model (a message with no model: the session's, else ``""``)."""
        out: dict[str, dict] = {}
        for model, toks in self.messages.values():
            acc = out.setdefault(model or self.model or "", {k: 0 for k in FIELDS})
            for k in FIELDS:
                acc[k] += toks[k]
        return out

    def total(self) -> dict:
        """Its tokens, every model's together."""
        out = {k: 0 for k in FIELDS}
        for t in self.tokens().values():
            for k in FIELDS:
                out[k] += t[k]
        return out

    def usd(self) -> float | None:
        """What it has spent, priced; None when any of its tokens are on a model with no price (or it saw none: 0)."""
        total = 0.0
        for model, t in self.tokens().items():
            if not any(t.values()):
                continue
            c = prices.estimate(model or None, t)
            if c is None:
                return None
            total += c
        return round(total, 6)

    def pending(self) -> list[str]:
        """The tools called and not yet answered, in the order called."""
        return list(self.calls.values())
