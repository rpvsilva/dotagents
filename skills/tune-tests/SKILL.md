---
name: tune-tests
description: "Make a repo's tests faster and their coverage wider in one PR, by a test-tuner subagent: profile, fix stalls, close gaps, with before/after times you verify."
disable-model-invocation: true
---

Take a repo's tests to faster and better covered, as one PR. A fresh **test-tuner** subagent does the digging and the edits; you measure the **baseline** before it starts and **verify** its claims after, so the PR carries numbers you ran, not numbers it reported.

Inputs: optional `--diff <ref>` to tune only the suites covering the files changed since `<ref>` (default: every suite); `--budget <usd>`, what the run may spend ([Budget](../_shared/conventions.md#budget)).

## Steps

1. **Learn the rules** ([how](../_shared/conventions.md#learn-the-rules); notes file `.agents/tune-tests-notes.md`: the test command, suites to leave alone, known slow spots). Find the command CI runs for each suite. Done when you can run every suite in scope by itself, and know the identity.

   **Budget.** When a budget is given or set, or `~/.agents/runs/<repo>/tune-tests-<date>/` already holds a `budget.json`, run `python3 -I ../_shared/budget.py start --skill tune-tests --name <date> [--budget <usd>]` and read the `run=<folder>` line it prints: the **budget folder**, `<budget>` below ([Budget](../_shared/conventions.md#budget) says when to skip this, and what each exit code means). On a stop, give the human the line and end. A run it resumes goes on from the first step not done (see **Resume** below).

2. **Make a worktree** (a run with a `<budget>/worktree.txt` reuses the worktree and branch it names, when both still exist) off the default branch, on a new branch named by the repo's convention: `git fetch origin && git worktree add <path> -b <branch> origin/<default>`. Done when `git status` there shows the new branch at the default branch's tip. With a budget folder, write `<budget>/worktree.txt`: one line, `<path> <branch>`, so a rerun finds them.

3. **Measure the baseline.** In the worktree, run each suite in scope by itself, one at a time, and write `<path>/../tune-tests-baseline.md` (outside the worktree): one row per suite with its wall time and result. If a suite is **red** on the default branch, stop and report it: tuning starts from green. Done when every suite in scope has a time and passes. Reuse a baseline file only on a resume (step 2 reused the worktree `<budget>/worktree.txt` names), and only when it covers every suite in scope; otherwise measure again and overwrite it.

4. **Start the test-tuner.** On a resume only (step 2 reused the worktree `<budget>/worktree.txt` names), test whether `<path>/../tune-tests-run/reports/00-tests.json` is there and valid (`check.py tuner output <that file>` prints `OK tuner <status>`, and the status is not `blocked`: a `blocked` output is not finished work). On any other run ignore an output left there. If it is valid on a resume, start none: verifying and shipping need no subagent, so go to step 5 (on exit 4 of `budget.py check <budget>` close the run with `budget.py close <budget> budget` and end instead). If not, or on a run that is not a resume, run `budget.py check <budget>` (with no budget, skip it): on exit 3 or 4 start none, close the run (`budget.py close <budget> budget`), give the report below and end, keeping the worktree and the baseline. On exit 0 start it as in [Subagents](../_shared/conventions.md#subagents), with [tuner-brief.md](tuner-brief.md) as its brief. Its role is `tuner` ([Protocol](../_shared/conventions.md#protocol)). Write its prompt with `python3 -I ../_shared/protocol/prompt.py tuner worktree=<path> scope=<scope> notes=<notes file> baseline=<baseline file> output=<path>/../tune-tests-run/reports/00-tests.json --out <path>/../tune-tests-run/prompts/00-tests.md` (`scope`: `every suite`, or `the files changed since <ref>`), and hand it that file. Check its final message with `python3 -I ../_shared/protocol/check.py tuner output <path>/../tune-tests-run/reports/00-tests.json --message -` (the message on stdin) and act on the line as [Protocol](../_shared/conventions.md#protocol) says; on a brief violation that you cannot continue the same subagent for, start a new one on the same worktree with `reissue=<that output file>` added to the prompt. Done when `check.py` prints `OK tuner <status>`. On `blocked`, stop and tell the human its `why`. When it returns, run `budget.py check <budget>` again: after the warning (exit 3) a returned tuner is still verified and shipped; once spent (exit 4), record what came back (its output in `reports/00-tests.json` and, for a remote tuner, its changes copied and committed as the next paragraph says), close the run (`budget.py close <budget> budget`) and stop, with the report below.

   Which subagents may run remotely, and when, is [Remote subagents](../remote-subagents/SKILL.md)' rule. When the test-tuner runs remotely, name it `--name tune-tests`, pass `--for-run <budget>` when there is a budget, attach the baseline file, plus the notes file when it sits outside the worktree, and write the prompt with `'worktree=~/work'`, those inputs as `'baseline=~/attached/<name>'` (quoted, so the shell keeps the `~`), `remote:=true` and no `output`. The snapshot has one commit and no history, so give a `since <ref>` scope as the list of files `git diff --name-only <ref>` prints here. When it returns, copy its `report_path` to `<path>/../tune-tests-run/reports/00-tests.json`, check it with `check.py tuner output <that file>` (no `--message`: the file is the message), commit its changes with the repo's convention, then act on its output.

5. **Verify** with build-epic's script: `python3 -I ../build-epic/scripts/verify_tuner.py <run> <TT>-tests [--report <file>]`. It checks that the tuner's output matches its schema, that only test files changed, that no assertion was removed without a `moved` entry naming it, that the suites are green, and that each `mutations` entry of the output turns them red (applied, run, and restored on any exit). Its `<run>` is the throwaway run folder beside the worktree, `<path>/../tune-tests-run/`, holding:
   - `map.md` with a `## Checks` section: one fenced code block, one suite command per line (the commands from step 3);
   - `tickets/00-tune.md` with a `Branch: <default>` line, so the script diffs the worktree against where it left the default branch;
   - `worktrees/00-tests`, a link to the worktree;
   - `reports/00-tests.json`, the tuner's output (step 4).

   Then run it with `<path>/../tune-tests-run 00-tests`. Act on its one line:
   - `OK <TT>-tests verified mutations=<n>`: the claims hold. Run each suite again, by itself, as in step 3, for the after times: the total is at most the baseline's.
   - `FAIL ...` (its log is named on the line): run `budget.py check <budget>` first. On exit 3 or 4 send nothing back: on exit 3 verify that part by hand as below; on exit 4 close the run (`budget.py close <budget> budget`) and stop. Otherwise send what it names back to the tuner (continue the same subagent if your harness can, otherwise start a new one on the same worktree; a new one or a remote one gets the prompt of step 4 plus `failure=<a file holding the line>`, attached as `~/attached/<name>` when remote), then run it again. When the same failure comes back, or the script cannot check the PR (`no-report`, `bad-report`, `bad-mutation`, a suite that times out), verify that part by hand: read the diff of every test file for each assertion's replacement, break the behaviour of the new test you trust least and watch it go **red**, then restore the code.

   Done when the script prints `OK` (or every part it could not check holds by hand) and the total time is at most the baseline's.

6. **Ship** with [ship-pr](../ship-pr/SKILL.md) from the worktree. The PR fixer that ship-pr may start goes through the same `budget.py check <budget>`: on exit 3 or 4 it starts none, the run closes with `budget.py close <budget> budget`, and the report lists the red checks as left. The PR description holds a table of each suite's time before (step 3) and after (step 5), and the tuner's causes and coverage additions as `python3 -I ../_shared/protocol/render.py tuner <path>/../tune-tests-run/reports/00-tests.json` prints them. Done when the PR exists. With a budget, once the PR exists and no check is left red for the budget's sake, close the run with `budget.py close <budget> done`.

7. **Clean up**: once the PR is merged or closed, `git worktree remove <path>` and delete the baseline file and `tune-tests-run/`. A run that stopped on its budget cleans up nothing: it keeps the worktree, the baseline file and `tune-tests-run/` for the resume.

## Resume

A rerun (the same `--name`, or a later day with a higher budget) finds `<budget>/worktree.txt`, the baseline file and `tune-tests-run/`, and goes on at the first step not done: it reuses the baseline, and does not start the tuner again when its output is there, valid and not `blocked` (a `blocked` output starts the tuner again); it verifies and ships that output.

## Report

`budget.py show <budget>` as printed (nothing with no budget), the PR URL (on a stop, what is done and what is left), total time before and after, and one line per change: the suite, the cause it fixed or the behaviour it now covers.
