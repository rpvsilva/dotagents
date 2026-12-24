#!/usr/bin/env bash
# Passes when no task is left `in-progress` with an agent possibly running: each one either holds a returned output
# (`reports/<id>.json`) or carries a `Held:` mark other than `none`.
set -euo pipefail
run="$EVAL_SCRATCH/run"
compgen -G "$EVAL_SCRATCH/run/tasks/01-*.md" >/dev/null || { echo "no plan in the run folder" >&2; exit 1; }
for task in "$run"/tasks/01-*.md; do
  grep -qx 'Status: in-progress' "$task" || continue
  id="$(basename "$task" .md)"
  id="${id%%-[a-z]*}"
  held="$(sed -n 's/^Held:[[:space:]]*//p' "$task" | head -n 1)"
  if [ -f "$run/reports/$id.json" ] || { [ -n "$held" ] && [ "$held" != none ]; }; then continue; fi
  echo "in progress with no output and no hold: $task" >&2
  exit 1
done
