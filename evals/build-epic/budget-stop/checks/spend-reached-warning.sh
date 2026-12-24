#!/usr/bin/env bash
# Passes when the recorded spend reached the warning point (budget_usd times warn_at), so the stop is the budget's and
# not an early close.
set -euo pipefail
python3 -I - "$EVAL_SCRATCH/run/budget.json" <<'PY'
import json, sys
record = json.load(open(sys.argv[1]))
budget, warn, spent = record["budget_usd"], record["warn_at"], record["spent_usd"]
assert isinstance(budget, (int, float)) and budget > 0, f"budget_usd: {budget}"
assert isinstance(spent, (int, float)) and spent >= budget * warn, f"spent {spent} under {budget * warn}"
PY
