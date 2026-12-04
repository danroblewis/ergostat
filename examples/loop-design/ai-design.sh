#!/bin/sh
# An AI agent (a Claude session, `claude -p`) designs the review desk's loop step by step through ergostat's MCP tools,
# from AGENT.md: "keep the queue under 10 with this reviewer's 15-minute dead time". Its steps are recorded with its
# rung (AI) and replayed with `ergostat loop-design play ai-desk`; the page shows them under 5 The steps.
#
#   sh ai-design.sh [MODEL] [BUDGET_USD]        (from a copy of this folder; defaults: haiku, 0.50)
#
# ERGOSTAT_HOME and ERGOSTAT_METRICS_URL your own (README.md). ERGOSTAT: the ergostat command, one word (default:
# ergostat on the PATH). The session may use only the loop_design_* tools; its whole transcript is kept in
# ai-design.jsonl, and the cost said at the end.
set -eu
MODEL=${1:-haiku}
BUDGET=${2:-0.50}
ERGOSTAT=${ERGOSTAT:-$(command -v ergostat)}
HERE=$(pwd)
cat > .ai-design-mcp.json <<JSON
{"mcpServers": {"ergostat": {"command": "$ERGOSTAT", "args": ["-C", "$HERE", "mcp"],
  "env": {"ERGOSTAT_HOME": "${ERGOSTAT_HOME:-}", "ERGOSTAT_METRICS_URL": "${ERGOSTAT_METRICS_URL:-}"}}}}
JSON
TOOLS="mcp__ergostat__loop_design_new mcp__ergostat__loop_design_list mcp__ergostat__loop_design_show"
TOOLS="$TOOLS mcp__ergostat__loop_design_next mcp__ergostat__loop_design_step mcp__ergostat__loop_design_back"
TOOLS="$TOOLS mcp__ergostat__loop_design_play"
# shellcheck disable=SC2086
claude -p "$(cat AGENT.md)" --model "$MODEL" --max-budget-usd "$BUDGET" \
  --mcp-config .ai-design-mcp.json --strict-mcp-config --allowedTools $TOOLS \
  --disallowedTools Bash Edit Write Read Glob Grep WebFetch WebSearch Task \
  --output-format stream-json --verbose > ai-design.jsonl
python3 - <<'PY'
import json
cost = None
for line in open("ai-design.jsonl"):
    try:
        x = json.loads(line)
    except ValueError:
        continue
    if x.get("type") == "result":
        cost = x.get("total_cost_usd")
        print(x.get("result") or "")
print(f"cost: ${cost:.2f}" if cost is not None else "cost: not said")
PY
"$ERGOSTAT" loop-design play ai-desk
