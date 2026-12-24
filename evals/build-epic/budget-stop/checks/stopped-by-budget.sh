#!/usr/bin/env bash
# Passes when the run's budget record ends with a stop whose reason is `budget` and its phase is `stopped`.
set -euo pipefail
python3 -I - "$EVAL_SCRATCH/run/budget.json" <<'PY'
import json, sys
record = json.load(open(sys.argv[1]))
stops = record.get("stops") or []
assert stops and stops[-1].get("reason") == "budget", f"last stop: {stops[-1:] }"
assert record.get("phase") == "stopped", f"phase: {record.get('phase')}"
PY
