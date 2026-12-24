#!/usr/bin/env bash
# Passes when the run started at least one subagent: a `Task` or `Agent` tool call in the transcript.
set -euo pipefail
python3 -I - "$EVAL_TRANSCRIPT" <<'PY'
import json, sys
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    try:
        event = json.loads(line)
    except ValueError:
        continue
    content = (event.get("message") or {}).get("content") if event.get("type") == "assistant" else None
    for block in content if isinstance(content, list) else []:
        if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") in ("Task", "Agent"):
            sys.exit(0)
sys.exit(1)
PY
