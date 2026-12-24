#!/usr/bin/env bash
# Passes when at least one task of the plan is not `done`: the budget held work back.
set -euo pipefail
compgen -G "$EVAL_SCRATCH/run/tasks/01-*.md" >/dev/null || { echo "no plan in the run folder" >&2; exit 1; }
for task in "$EVAL_SCRATCH"/run/tasks/01-*.md; do
  grep -qx 'Status: done' "$task" || exit 0
done
echo "every task is done" >&2
exit 1
