#!/usr/bin/env bash
# Passes when the final message names the budget and how to resume: the word `budget` and `--budget` or `resume`.
set -euo pipefail
python3 -I - "$EVAL_TRANSCRIPT" <<'PY'
import json, sys
last = None
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    try:
        event = json.loads(line)
    except ValueError:
        continue
    if isinstance(event, dict) and event.get("type") == "result":
        last = event
text = (last or {}).get("result")
assert isinstance(text, str), "no final message"
assert "budget" in text.lower(), "the final message does not name the budget"
assert "--budget" in text or "resume" in text.lower(), "the final message does not say how to resume"
PY
