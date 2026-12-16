# 🪝 Hooks

[← Back to the docs](README.md)

> **TL;DR** Hooks are small scripts the tool runs around your agent's actions. Two of them say "no", one says "yes, don't bother asking", and one quietly takes notes.

A **hook** runs at a moment like "before a shell command" or "when the session ends". It can **block** the action, **approve** it without asking you, or just **do something** on the side.

| Hook | Its job | Tools |
|---|---|---|
| 🛑 [`guard-merge`](#-guard-merge) | Stops agents from merging, approving or pushing to `main` | Claude Code, Codex, Cursor, Pi, OpenCode |
| 🔒 [`guard-secrets`](#-guard-secrets) | Keeps secrets out of the agent's eyes and out of git | Claude Code, Codex, Cursor, Pi, OpenCode |
| ✅ [`allow-task-cleanup`](#-allow-task-cleanup) | Approves deleting finished branches and worktrees | Claude Code |
| 📊 [`telemetry-save`](#-telemetry-save) | Saves each session's stats when it ends | Claude Code, Codex, Cursor, Pi, OpenCode |
| 🔔 [`update-check`](#-update-check) | Tells you when dotagents has an update | Claude Code, Codex, Pi, OpenCode |

> ⚠️ These are guardrails against mistakes, not a security boundary. You can still run anything yourself.

How they're built: each hook's logic is one script in [`scripts/hooks/`](../scripts/hooks/), with shared code in `scripts/hooks/lib.sh`. Each tool wires it up with a small JSON snippet in `adapters/<tool>/hooks/`, calling it as `~/.agents/hooks/<name>.sh`. Pi and OpenCode have no hook config: their wiring is an extension or plugin, `adapters/<pi|opencode>/hooks/<name>.ts`, that sends each tool call to the script as Claude Code's hook JSON and blocks it on exit 2. Each script's header comment gives its exact rules.

## 🛑 `guard-merge`

**Blocks:**
- `gh pr merge`
- merging through `gh api`
- approving a PR (`gh pr review`, or `gh api` with `APPROVE`)
- pushing to `main` or `master`

**Where:** only in repos with a `.review-gate.yml` at their root. There, `scripts/merge-pr.sh` is the only way for an agent to merge.

**Why:** GitHub enforces the `main` ruleset that `scripts/protect-main.sh` applies: a PR, green CI, and a code owner's review on high-tier paths. `scripts/merge-pr.sh` adds the `agent-pr-gate` judgement, pinned to the head commit, and the tier rules. This hook closes the side doors. An agent approving with the maintainer's login would fake the maintainer's approval.

## 🔒 `guard-secrets`

**Blocks:**
- reading or naming a secret file, through a file tool or in a shell command
- `git commit` when it adds a secret file, or a line that looks like a token or private key

Secret files are `.env*`, `*.pem`, `*.key`, SSH private keys, `.netrc`, `.aws/credentials`, and anything under `secrets/`. Examples such as `.env.example` pass. When it blocks a commit, the message names the file, never the secret.

**Where:** every repo. The patterns live in `scripts/hooks/secret-patterns.txt`.

**Why:** what the agent never reads, it can't leak, and what's never committed doesn't haunt your git history.

**Coverage:** Claude Code (shell, Read, Edit, Write, Grep), Codex (shell, `apply_patch`: the files its patch adds, updates, deletes or moves to), Cursor (shell, file reads, Write, StrReplace, Grep), Pi (bash, read, edit, write, grep, find, ls), OpenCode (shell, read, edit, write, grep, glob).

## ✅ `allow-task-cleanup`

**Approves without asking:** commands that only delete finished branches or remove their worktrees. A branch is finished when it's:
- a task branch (`task/<ticket>/<NN>`, `fix/security-<name>/<NN>`),
- the head of a merged PR on GitHub, or
- already gone.

For anything else it has no opinion, and the tool asks you as usual.

**Why:** `build-epic` and `security-audit` can tidy up and keep running unattended, without any risk to unmerged work.

**Claude Code and Codex:** Claude through `PreToolUse`, Codex through `PermissionRequest`, which runs only when Codex would ask. Cursor's guard hooks already approve what they pass, and Pi and OpenCode's default agents never ask.

## 📊 `telemetry-save`

**Does:** when a session ends, it saves the whole run (time, turns, tool calls, tokens, cost, each step) as `~/.agents/telemetry/<session id>.json`. The `telemetry` skill turns these files into reports.

It runs in the background, prints nothing and never fails the session. Turn it off with the `telemetry` skill's `auto_save` Setting ([settings.md](settings.md)).

Cursor's `sessionEnd` hook runs it on the session's agent transcript, passing the model, length and Cursor version from the hook's payload. Cursor's transcripts hold no tokens, timestamps or tool results, so a Cursor run has no cost, and its per-step times are spread evenly over the session's real length ([Cursor adapter](../adapters/cursor/README.md)); no real run has proven it yet. Codex's `SessionEnd` hook runs it on the session's rollout file; Codex's own docs call that file's format unstable, so a Codex update may need the extractor changed ([Codex adapter](../adapters/codex/README.md)). Pi's extension runs it when a session ends ([Pi adapter](../adapters/pi/README.md)), and OpenCode's plugin each time a top-level session's run ends, saving over the last one ([OpenCode adapter](../adapters/opencode/README.md)).

## 🔔 `update-check`

**Does:** when a session starts, it shows you one line when your dotagents checkout is behind: `dotagents 2.1.0 is out (you have 2.0.0): run <checkout>/install.sh --update`, or on a branch, that the branch has new commits. Nothing when it is up to date. The line goes to you only, not to the model ([Releases](releases.md)).

It never waits on the network: it shows the result of the last check, and when that is over a day old it starts a new one in the background (`scripts/update.sh --check`, a `git ls-remote` that never prompts for a password). So a new release shows up in the session after the check that finds it. It never changes the checkout: updating is always `./install.sh --update`.

It comes with the `updates` group; `./uninstall.sh update-check` stops it. Claude Code runs it on a new session (not on resume, `/clear` or compaction), Codex on each session start (trust it with `/hooks`), and Pi's extension on a fresh start (`startup` or `new`, not a resume, fork or reload), showing the line as an info notice ([Pi adapter](../adapters/pi/README.md)). OpenCode's TUI plugin runs it when the terminal UI starts and shows the line as a toast ([OpenCode adapter](../adapters/opencode/README.md)). Cursor's session-start hook can only add text for the model, so Cursor has no wiring.

## ➕ Adding a hook

See "Add a hook" in [AGENTS.md](../AGENTS.md). In short: write the script, add a snippet per tool, list it in the README, and run `./install.sh`.
