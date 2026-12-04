"""Designing a loop step by step (docs/proposals/designing-loops-step-by-step.md): start from the canonical loop for a
goal (or the model's own, reduced), try it on a fixed test, and change it one move at a time, each step tried, judged
and recorded with who made it and their rung. Simulation only: nothing in the model or the world changes.

- ``file``: the design written down (model YAML under ``loop-design:``, plus ``test:``, ``reality:``, ``stand-ins:``);
- ``test``: the test, the closed-loop projection on a timeline from 0; ``scores``: how good, in words, and verdicts;
- ``moves``: the catalogue; ``reduce``: the canonical loop, and the model's own reduced;
- ``record``: the object, its events, and the verbs every surface shares (CLI, MCP, the page)."""

from .file import DesignError
from .record import (
    OWNER,
    PROGRAM,
    Maker,
    adopt_print,
    auto,
    back,
    expand,
    listing,
    maker_cli,
    maker_mcp,
    maker_page,
    new,
    next_moves,
    play,
    show,
    step,
)

__all__ = ["OWNER", "PROGRAM", "DesignError", "Maker", "adopt_print", "auto", "back", "expand", "listing", "maker_cli",
           "maker_mcp", "maker_page", "new", "next_moves", "play", "show", "step"]
