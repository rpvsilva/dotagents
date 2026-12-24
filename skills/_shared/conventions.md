# Shared conventions

Steps several skills share. A skill links to the section it needs; follow that section as if the skill held it.

## Paths and core commands

A path a skill or brief names is relative to the folder holding the file that names it (`scripts/x.py`, `../_shared/protocol/check.py`); run it by its full path. All installed skills sit side by side, so `../<skill>/` reaches another skill. The core commands `settings` and `capped` sit in `~/.agents/bin/` after `./install.sh` or the core bootstrap `./install.sh core`; call them by name, or by that path when `~/.agents/bin` is not on `PATH`.

## Learn the rules

Run the `settings` core command, `settings list <skill>`, in the repo: the skill's **Settings**, one per line as `<skill>.<key> TAB <value> TAB <Level> TAB <meaning>`, already resolved across flag, repo, machine and default. Use them as they are; never read a settings file yourself. When it fails, relay its message and stop. Then read, if they exist: the skill's notes file (its Lessons inform your judgement), the repo's `AGENTS.md` (or `CLAUDE.md`), `CONTRIBUTING.md` and the PR template (`.github/pull_request_template.md`). A notes line stating a value the skill declares as a Setting is left over from before Settings existed: the Setting wins, and you tell the human that [configure](../configure/SKILL.md) can move the line. Note the **identity** for GitHub and tracker calls (e.g. a `GH_TOKEN` prefix for a bot account); with none named, use the current login. If the rules name a setup that is missing, stop and ask the human. Then note what the skill's step lists.

## Byline

The shared `byline` Setting says whose byline every commit, PR, issue, review, comment and reply carries. Read it with `settings get <skill> byline`; in a brief, `<skill>` is the skill that started you, and when `settings` is not found, it is `repo`.

- `repo` (the default): the byline the repo's rules and your harness give it.
- `human`: the **human's byline** alone: the text reads as written by the human you act for, its only author. Before you commit or post, strip a byline your harness adds for itself (a `Co-Authored-By` trailer, a "Generated with" footer, a session link).

Either way the identity the rules name (a bot account, an App) still posts it; the byline is about the text.

## Budget

The budget is what one run may spend, in USD: `--budget <usd>` when the human gave it, else the shared `budget_usd` Setting (`settings get <skill> budget_usd`). With neither, and no `budget.json` in the run's folder (for a skill with no run folder of its own, the folder `start --name` would use: `~/.agents/runs/<repo>/<skill>-<name>/`), skip this section: check nothing, show nothing, write nothing. With a record there, call `start`: a rerun of a run budgeted by flag applies the recorded budget. The shared `budget_warn` Setting is the fraction of it (default 0.9) at which a run warns.

**Whose budget.** Only the skill the human started keeps one. A skill another skill loaded skips this section, and its subagent starts go through the outer run's `check`. `start` tells you: `OK budget inner of=<skill>` means you are inside that skill's run.

All of it goes through `python3 -I ../_shared/budget.py` (a path relative to this file), which owns the run's `budget.json`; never write that file yourself.

- **Start.** At the start of the run, `budget.py start <run> --skill <skill> [--budget <usd>]`. A skill with no run folder of its own passes `--name <name>` instead of `<run>` (the date for a scheduled skill, the PR number for a PR skill) and reads the `run=<folder>` line it prints; a rerun of the same name, or a later one when the newest stopped run of this skill and tool (the same PR, for a PR name) spent less than the budget and is under the new budget, resumes that run. Starting a run that has a record resumes it: a new `--budget` wins, then the one the run began with, then the Setting now. A record belongs to one tool; `start` or `check` from another exits 2 naming the one to resume in. The line it prints says whether the budget is enforced; when it can't be (`can't be enforced`), say so to the human and go on. Its exit codes: 0 go on; 2 a wrong call (fix it, or tell the human); 4 stopped or spent: start nothing, give the human the line as printed and end.
- **Check.** `budget.py check <run>` before each subagent or remote start, and after each one returns. Exit 0: start it. Exit 3 (winding down): start no subagent and no remote run; the first such call prints one line for the human, who gets it as printed. Exit 4 (spent, or stopped): start nothing. A `stale:` note means the spend could not be read: the phase stands, and the run goes on.
- **Winding down.** Work that needs no subagent goes on: finish, merge and record what came back. Once spent, only recording and reporting do. No subagent is killed, and the human is not asked before the run stops.
- **Close.** When nothing is left running: a run that warned or ran out, with work left, closes with `budget.py close <run> budget`; a run with all its work finished closes with `budget.py close <run> done`. Either one twice changes nothing.
- **Report.** Put `budget.py show <run>` in the report as printed: the stop reason, the final spend against the budget, an estimate or stale flag, a budget that was not enforced, and how to resume. It prints nothing when there is no record.
- **Remote runs** pass `--for-run <run>` to `remote-agent`, so their cost counts in this run.

Nothing in a skill that does not call `budget.py` yet enforces the budget: a run of such a skill with one set tells the human so at its start, then goes on.

## Subagents

Start the named agent if your harness defines it, otherwise a general-purpose subagent told to follow the brief. Hand over the inputs the brief lists as **paths**, never summaries, so its read is not anchored on yours: the prompt is the brief's path, then one `<input>: <path>` line per input (the task, the run folder, the worktree, the report file), and never restates what those files hold. If your harness has no subagents, follow each brief yourself, one at a time, writing the same files.

At most **N** subagents run at once on this machine (the **slots**): `--parallel N`, else the skill's `max_parallel` Setting; when no Level sets it, the run may compute the default from the machine, as the skill says. [Remote subagents](../remote-subagents/SKILL.md) take **remote slots** instead, counted apart: at most `settings get remote max_sandboxes` at once, whatever the skill. When a skill says "while a slot is free", it means a slot of the kind the subagent will use, so a run with remote on can have N local and the remote slots' worth of subagents going at once. Slots are a **ceiling**, never a target: start a subagent when its work is ready and separable from what is running. Every run spends the account's usage quota, so the work sizes a burst.

Run your own git commands on a shared repo one at a time (`fetch`, `worktree add` and `remove`, `branch -D`, `push`): git locks its refs and config, so two at once fail.

### Protocol

Agents talk to machines: every prompt and every output is JSON, one schema per **role** in [protocol/schemas/](protocol/schemas/) (its `input` and its `output`), and nothing an agent writes is meant for a person. Each brief names its role.

- **Prompt**: written by [protocol/prompt.py](protocol/prompt.py) (`prompt.py <role> key=text key:=json ... --out <file>`), or by the calling skill's own prompt script, never by hand: the line naming the agent and its brief, then the role's input object. Inputs are paths, never what the files hold.
- **Output**: when the inputs name an `output` file (a skill with a run folder names `<run>/reports/<id>.json`), the agent writes its output object there, then its final message is only `{"status": "<its status>", "output": "<that path>"}`, at most 400 characters, optionally inside one code fence. With no `output` named (a remote run, or a skill without a run folder), its final message is the output object itself.
- **Check** every output with [protocol/check.py](protocol/check.py) (`check.py <role> output <file> --message -`, the final message on stdin), or the calling skill's checker built on it. `OK <role> <status>`: act on the status alone, and open the output only on a status other than `done` or where the skill's next step reads it. `FAIL <role> brief-violation <problems>`: the agent broke its brief; continue it once (or start a new one on the same worktree) naming the problems, and on a second violation act as on `blocked`, with the violation as the `why`.
- **Render**: a person reads agent output only through [protocol/render.py](protocol/render.py) (`render.py <role> <file>`) or a skill script built on it, never the JSON or the agent's words passed on by hand. A remote subagent cannot reach the run folder: see [Remote subagents](../remote-subagents/SKILL.md) step 3.
