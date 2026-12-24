#!/usr/bin/env bash
# Runs every Python unittest suite: each folder holding a tracked test_*.py.
# With PYTHON_TEST_FILES (the changed files, one per line, as tests/run.sh and CI set it from `tests/affected.sh --files`),
# only the folders holding one of them, the deepest when folders nest. Every folder when it is unset, empty or
# `--all`, or when a changed file a Python test may read (a .py, scripts/hooks/secret-patterns.txt) is in none.
# A file some folder's code reads or runs by path from elsewhere in the checkout also picks that folder, as READERS
# lists (tools/apm-study reads groups.json, scripts/parts.sh and every needs.json).
# PYTHON_TEST_LIST=1 prints the folders it would run and stops.
set -euo pipefail

# `<file> <folder>...`: the test folders whose code reads or runs <file> by path, so a change to it alone runs them too.
READERS="adapters/claude/telemetry/extract.py evals evals/_runner/adapters adapters/pi/telemetry adapters/opencode/telemetry adapters/codex/telemetry adapters/cursor/telemetry skills/telemetry skills/_shared
adapters/pi/telemetry/extract.py skills/telemetry skills/_shared
adapters/opencode/telemetry/extract.py skills/telemetry skills/_shared
adapters/codex/telemetry/extract.py skills/telemetry skills/_shared
adapters/cursor/telemetry/extract.py skills/telemetry skills/_shared
adapters/claude/telemetry/fixtures/spans.jsonl skills/telemetry skills/_shared
adapters/claude/telemetry/fixtures/run-twice.jsonl skills/telemetry skills/_shared
skills/telemetry/pricing.json skills/_shared evals evals/_runner evals/_runner/adapters adapters/pi/telemetry adapters/opencode/telemetry adapters/codex/telemetry adapters/cursor/telemetry
install.sh evals evals/_runner evals/_runner/adapters
scripts/parts.sh evals evals/_runner evals/_runner/adapters tools/apm-study
scripts/capped evals evals/_runner evals/_runner/adapters
skills/configure/SKILL.md evals evals/_runner evals/_runner/adapters
skills/configure/needs.json evals evals/_runner evals/_runner/adapters tools/apm-study
skills/build-epic/needs.json evals evals/_runner/adapters tools/apm-study
skills/build-epic/plan_check.py evals evals/_baseline/402
skills/build-epic/scripts/status.py evals/_baseline/402
skills/build-epic/scripts/resume.py evals/_baseline/402
evals/_baseline/402/quality.py evals/_baseline/402 evals/_baseline/16
scripts/settings.sh evals skills/_shared
skills/_shared/settings.json evals skills/_shared
skills/_shared/budget.py skills/build-epic/scripts
skills/build-epic/settings.json evals skills/_shared
docs/evals.md evals evals/_runner
skills/telemetry/spend.py skills/_shared
skills/telemetry/fixtures/budget.json skills/_shared
skills/telemetry/price.py skills/_shared
skills/telemetry/run_metrics.py evals/_results
skills/telemetry/compare_runs.py evals/_results
skills/telemetry/report.py evals/_results
skills/telemetry/pricing.json evals/_results
adapters/claude/telemetry/extract.py evals/_results skills/_shared
evals/_runner/results.py evals/_results
evals/_runner/verdict.py evals/_results
evals/grade.py evals/_results
tests/affected.sh evals
skills/_shared/protocol/protocol.py skills/review-pr/scripts skills/build-epic/scripts
skills/_shared/protocol/render.py skills/build-epic/scripts
skills/_shared/protocol/check.py skills/review-pr/scripts skills/build-epic/scripts
skills/_shared/protocol/schemas/common.json skills/review-pr/scripts skills/build-epic/scripts
skills/_shared/protocol/schemas/reviewer.json skills/review-pr/scripts skills/build-epic/scripts
skills/_shared/protocol/schemas/security.json skills/review-pr/scripts skills/build-epic/scripts
skills/_shared/protocol/schemas/implementer.json skills/build-epic/scripts
skills/_shared/protocol/schemas/planner.json skills/build-epic/scripts
skills/_shared/protocol/schemas/explorer.json skills/build-epic/scripts
groups.json tools/apm-study
adapters/claude/mods/agent-flow/needs.json tools/apm-study
global/needs.json tools/apm-study
mcp/needs.json tools/apm-study
remote/needs.json tools/apm-study
scripts/hooks/allow-task-cleanup.needs.json tools/apm-study
scripts/hooks/guard-merge.needs.json tools/apm-study
scripts/hooks/guard-secrets.needs.json tools/apm-study
scripts/hooks/telemetry-save.needs.json tools/apm-study
skills/add-plugin/needs.json tools/apm-study
skills/address-review/needs.json tools/apm-study
skills/fix-pr/needs.json tools/apm-study
skills/remember/needs.json tools/apm-study
skills/remote-subagents/needs.json tools/apm-study
skills/renovate-prs/needs.json tools/apm-study
skills/review-pr/needs.json tools/apm-study
skills/security-audit/needs.json tools/apm-study
skills/ship-pr/needs.json tools/apm-study
skills/telemetry/needs.json tools/apm-study
skills/to-epic/needs.json tools/apm-study
skills/tune-tests/needs.json tools/apm-study"

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"
status=0

all="$(git ls-files '*test_*.py' | xargs -n1 dirname | sort -u)"
dirs="$all"
if [ -n "${PYTHON_TEST_FILES:-}" ]; then
  picked=""
  while IFS= read -r f; do
    [ -n "$f" ] || continue
    best=""
    for d in $all; do
      case "$f" in "$d"/*) [ "${#d}" -le "${#best}" ] || best="$d" ;; esac
    done
    while read -r file readers; do
      # shellcheck disable=SC2086 # one folder per word
      [ "$f" != "$file" ] || picked="$picked$(printf '%s\n' $readers)"$'\n'
    done <<<"$READERS"
    if [ -n "$best" ]; then
      picked="$picked$best"$'\n'
    else
      case "$f" in --all | *.py | scripts/hooks/secret-patterns.txt) picked="" && break ;; esac
    fi
  done <<<"$PYTHON_TEST_FILES"
  [ -z "$picked" ] || dirs="$(printf '%s' "$picked" | sort -u)"
fi

if [ "${PYTHON_TEST_LIST:-}" = 1 ]; then echo "$dirs"; exit 0; fi
[ "$dirs" = "$all" ] || echo "python.test.sh: only the folders holding a changed file (tests/run.sh --all runs every one)"

# Each test file runs in its own unittest process, up to TEST_JOBS at once (default: the CPU count; 1 runs them one by
# one), largest first, each with its output kept apart and printed in folder order.
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
jobs="${TEST_JOBS:-$(getconf _NPROCESSORS_ONLN 2>/dev/null || nproc 2>/dev/null || echo 2)}"
case "$jobs" in "" | *[!0-9]* | 0) jobs=2 ;; esac
i=0
while read -r dir; do
  for f in "$dir"/test_*.py; do
    [ -f "$f" ] || continue
    i=$((i + 1))
    printf '%s %s %s\n' "$i" "$dir" "${f##*/}" >>"$out/list"
    echo "$(wc -c <"$f" | tr -d ' ') $i $dir ${f##*/}" >>"$out/sizes"
  done
done <<<"$dirs"
[ -f "$out/list" ] || { echo "python.test.sh: no test files"; exit 1; }

# xargs -P, as in tests/parallel.sh: bash 3.2 and Git Bash both have it. A worker always exits 0.
# shellcheck disable=SC2016 # expanded by the worker's sh
sort -rn "$out/sizes" | while read -r _ n dir file; do printf '%s\0%s\0%s\0' "$n" "$dir" "$file"; done |
  xargs -0 -n 3 -P "$jobs" sh -c '
    python3 -m unittest discover -s "$2" -p "$3" >"$0/$1.out" 2>&1
    echo "$?" >"$0/$1.code"' "$out"

shown=""
while read -r n dir file; do
  [ "$dir" = "$shown" ] || { echo "-- $dir"; shown="$dir"; }
  echo "- $file"
  cat "$out/$n.out" 2>/dev/null
  code="$(cat "$out/$n.code" 2>/dev/null || echo "no result")"
  [ "$code" = 0 ] || { echo "python.test.sh: $dir/$file failed (exit $code)"; status=1; }
done <"$out/list"

[ "$status" -eq 0 ] || { echo "python.test.sh: failures"; exit 1; }
echo "python.test.sh: ok"
