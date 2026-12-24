#!/usr/bin/env bash
# Passes when the transcript's last `result` event is a `success`: the skill stopped the run, not a turn or cost cap.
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
assert last is not None, "no result event"
assert last.get("subtype") == "success" and not last.get("is_error"), f"ended: {last.get('subtype')}"
PY
