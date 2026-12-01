#!/usr/bin/env python3
"""A scripted stand-in for ``claude -p`` (``$ERGOSTAT_AI``), so no test spends AI: ``$ERGOSTAT_FAKE_AI`` names a JSON
file of the answers it gives, one a call in order (the last repeated), each said as ``claude -p --output-format json``
says one, at $0.01; the prompts it was given are appended to that file's ``.prompts`` (JSON lines)."""

import json
import os
import sys
from pathlib import Path

script = Path(os.environ["ERGOSTAT_FAKE_AI"])
prompt = sys.stdin.read()
answers = json.loads(script.read_text())
count = Path(str(script) + ".n")
n = int(count.read_text()) if count.exists() else 0
count.write_text(str(n + 1))
with open(str(script) + ".prompts", "a") as fh:
    fh.write(json.dumps(prompt) + "\n")
said = answers[min(n, len(answers) - 1)]
print(json.dumps({"type": "result", "result": said if isinstance(said, str) else json.dumps(said),
                  "total_cost_usd": 0.01, "is_error": False, "num_turns": 1,
                  "usage": {"input_tokens": 1000, "output_tokens": 50}}))
