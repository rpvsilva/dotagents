---
name: fix-pr
description: Take one PR's failing checks from red to green and push; never merges. Also the pr-fixer agent's brief.
disable-model-invocation: true
---

Take one PR (or a few coupled ones sharing a branch) from **red** to **green**: reproduce the failure, fix its root cause, push. Merging belongs to whoever started you.

Inputs: the PR number(s). Optional: `--budget <usd>`, what the run may spend ([Budget](../_shared/conventions.md#budget)). When an orchestrator started you, its message may also carry the branch, the repo's commands, and an **extra brief**: steps for its kind of PR (e.g. Renovate's lock regeneration). Rules in the extra brief and the Lessons in `.agents/fix-pr-notes.md` override the steps below.

## Budget

Only when the human started you. Started by another skill, or as the `pr-fixer` agent, you keep no budget and skip this section: you are in that case when your message names an orchestrator, or you were started as a subagent. Otherwise, follow [Budget](../_shared/conventions.md#budget): `budget.py start --name <PR> --skill fix-pr [--budget <usd>]` first, when a budget is given or set, or `~/.agents/runs/<repo>/fix-pr-<PR>/` holds a `budget.json` (with none, skip this section) (exit 4: give the human the line and end; with a budget set, its `run=<folder>` line is the `<run>` of every `check`, `close` and `show` below), and `budget.py check <run>` before each of steps 3 to 6. You start no subagent, so on winding down (exit 3) go on. Once spent (exit 4), stop before the next step and report the branch: what is committed, what is pushed, what still fails. Close with `budget.py close <run> done` or `budget`, and put `budget.py show <run>` in the report.

## Steps

1. **Learn the repo.** [Learn the rules](../_shared/conventions.md#learn-the-rules) with notes file `.agents/fix-pr-notes.md`. Find the install, lint, test and build commands from the PR CI workflow and the manifest's scripts, unless you were given them. Done when you can name each command CI runs.

2. **Check out the branch** in its own git worktree, unless you are already in one: `git fetch origin && git worktree add <path> -B <branch> origin/<branch>`. Done when `git status` shows the PR branch at its remote head.

3. **Find the failure.** `gh pr checks <n>`, then the failing jobs' logs (`gh run view <run-id> --log-failed`). Run the failing command locally until it goes **red** the same way. If it also fails on `origin/main`, it is pre-existing: note it and leave it alone. Done when you can reproduce every failure, or have marked it pre-existing or CI-only (a missing secret, a flaky runner).

4. **Fix the root cause.** Follow the extra brief here if you have one. Otherwise make the smallest change that fixes the cause, not the symptom; every test stays as strict as it was. Done when the command from step 3 passes locally.

5. **Run every check** CI runs (step 1). Done when all pass, or the only failures are pre-existing ones.

6. **Push.** Commit only the fix, using the repo's commit convention, under the [Setting's byline](../_shared/conventions.md#byline), and push to the PR branch. After a rebase, push with `--force-with-lease=<branch>:<old-sha>`. Done when `gh pr checks <n> --watch` ends **green**, or a failure remains that you cannot reproduce locally.

## Report

**fixed**: the pushed SHA, files changed, what the cause was, and check results. Or **blocked**: what fails, why you could not fix it, and what would unblock it. Add any pre-existing failures under both.
