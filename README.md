<div align="center">

# 🤖 dotagents

**One AI setup, written once, shared by every coding tool.**

[![CI](https://github.com/rpvsilva/dotagents/actions/workflows/ci.yml/badge.svg)](https://github.com/rpvsilva/dotagents/actions/workflows/ci.yml)
![Claude Code](https://img.shields.io/badge/Claude_Code-supported-D97757?logo=anthropic&logoColor=white)
![Codex](https://img.shields.io/badge/Codex-supported-412991?logo=openai&logoColor=white)
![Cursor](https://img.shields.io/badge/Cursor-partial-000000?logo=cursor&logoColor=white)
![Pi](https://img.shields.io/badge/Pi-supported-5A5A5A)
![OpenCode](https://img.shields.io/badge/OpenCode-partial-211E1E)
![Shell](https://img.shields.io/badge/shell-bash_3.2+-4EAA25?logo=gnubash&logoColor=white)

🧩 14 skills · 🧑‍🤝‍🧑 9 subagents · 🪝 5 hooks · 🔌 2 MCP servers · ☁️ remote runs

[Tool support](#-tool-support) · [What's included](#-whats-included) · [Install](#-install) · [Use](#-use) · [Docs](#-docs) · [Contributing](#-contributing)

</div>

---

One portable source of skills, subagents, hooks and MCP servers, written once and shared by Claude Code, Codex, Cursor, Pi and OpenCode, and installed by [group](#-groups): take the features you want and leave the rest.

Each tool keeps its own instructions, skills, MCP servers and hooks in its own folder, in its own format. Keeping them in sync by hand means they drift, and switching tools or machines means starting over. This repo is the single source of truth. `install.sh` links it into each tool's config, so editing a file here changes every tool at once.

```mermaid
flowchart LR
  repo["dotagents repo<br/>skills, instructions,<br/>hooks, MCP servers"]
  install["install.sh<br/>(symlinks + merges)"]
  shared["~/.agents/<br/>skills, hooks, bin"]
  claude["~/.claude/"]
  codex["~/.codex/"]
  cursor["~/.cursor/"]
  pi["~/.pi/agent/"]
  opencode["~/.config/opencode/"]
  repo --> install --> shared
  install --> claude
  install --> codex
  install --> cursor
  install --> pi
  install --> opencode
  classDef src fill:#D97757,stroke:#B4532F,color:#fff
  classDef tool fill:#3B82F6,stroke:#1D4ED8,color:#fff
  classDef hub fill:#10B981,stroke:#047857,color:#fff
  class repo,install src
  class shared hub
  class claude,codex,cursor,pi,opencode tool
```

> [!TIP]
> Terms like Setting, Lesson and Level have a precise meaning here: see [GLOSSARY.md](GLOSSARY.md).

## 🧭 Tool support

✅ works · 🟡 partly, or not yet proven by a real run · ❌ not available · — not applicable: the tool has nothing like it

| Feature | Claude Code | Codex | Cursor | Pi | OpenCode |
|---|:---:|:---:|:---:|:---:|:---:|
| Skills | ✅ | ✅ | ✅ ⁸ | ✅ | ✅ |
| Global instructions (`global/AGENTS.md`) | ✅ | ✅ | ❌ ⁹ | ✅ | ✅ |
| Subagents | ✅ | ✅ | ✅ | ✅ ¹ | ✅ |
| MCP servers | ✅ | ✅ | ✅ | ✅ | ✅ |
| Agent identity guardrails (no PR approvals, no borrowed `gh` token) | ✅ | ✅ | ✅ ² | ✅ | ✅ |
| `guard-merge` hook | ✅ | ✅ | ✅ | ✅ | ✅ |
| `guard-secrets` hook | ✅ | ✅ ³ | 🟡 ⁴ | ✅ | ✅ |
| `allow-task-cleanup` hook | ✅ | ✅ ¹⁰ | — ⁵ | — ⁵ | — ⁵ |
| Telemetry (`telemetry-save` and reports) | ✅ | ✅ ¹¹ | 🟡 ¹⁵ | ✅ | ✅ |
| Skill budgets (`budget_usd`: a run's spend is checked and stops it) | ✅ | ✅ | ❌ ¹⁶ | ✅ | ✅ |
| Starting remote runs from the tool | ✅ | ✅ | 🟡 ⁶ | ✅ | ✅ |
| Running as the remote harness | ✅ | ✅ | ❌ | ✅ | ✅ |
| Evals (`evals/run.py --tool`) | ✅ | ✅ ¹⁴ | 🟡 ⁷ | ✅ | ✅ |
| Plugins (`adapters/claude/plugins.txt`) | ✅ | ✅ ¹² | ❌ | ❌ | ❌ |
| Mods | ✅ | — ¹³ | — ¹³ | — ¹³ | — ¹³ |
| Lean build-epic launcher | ✅ | ❌ | ❌ | ❌ | ❌ |

1. Through [pi-subagents](https://github.com/nicobailon/pi-subagents), which `install.sh pi` installs.
2. A `beforeShellExecution` hook, since Cursor's deny list matches only a command's first word.
3. Shell commands, and file edits through `apply_patch` (proven by a real run on Codex 0.177). Codex has no file-read tool of its own: it reads through the shell.
4. Shell commands, file reads, and edits and writes through a `preToolUse` hook; the edit check is not yet proven by a real run.
5. Not needed: Cursor's guard hooks already approve what they pass, and Pi and OpenCode's default agents never ask.
6. `remote-agent` runs from any shell, but starting it from Cursor is untested.
7. Not yet proven by a real run; Cursor also reports no tokens, so its cost is always `unknown`.
8. Cursor (now Grok Build) reads `~/.agents/skills` itself, which `install.sh` fills.
9. Cursor keeps user rules in its settings, not in a file, so there is nothing to link.
10. Through Codex's `PermissionRequest` hook, which runs only when Codex would ask (proven by a real run on Codex 0.177).
11. From Codex's session files (proven by a real run on Codex 0.177), whose format Codex calls unstable, so a Codex update may need the extractor changed. `pricing.json` prices no OpenAI model yet, so cost is `unknown`.
12. Codex reads Claude's plugin and marketplace format, so `install.sh codex` installs the same list (proven by a real run on Codex 0.177).
13. A mod uses Claude Code's own extension API (panes, hooks on its UI); the other tools have none.
14. Through `CODEX_API_KEY`, or the gateway without one (proven by real runs on Codex 0.177 through the gateway: `configure/repo-two-agents` passed 3 of 3 runs with `openrouter/openai/gpt-6.2-sol`, each opening the `configure` skill).
15. Through Cursor's `sessionEnd` hook, not yet proven by a real run. Cursor's transcripts hold no tokens, timestamps or tool results: cost is always `unknown`, and per-step times are spread evenly over the session's real length.
16. A budget is enforced where the tool's logs hold token counts, which Cursor's do not: a run there with a budget set says so at its start and goes on unchecked.

How each piece is wired, per tool: [docs/how-it-works.md](docs/how-it-works.md).

## 📦 What's included

### 📝 Instructions

[`global/AGENTS.md`](global/AGENTS.md) holds the maintainer's personal instructions for every project, kept as an example (the `personal` group). It's linked as `~/.claude/CLAUDE.md` and `~/.codex/AGENTS.md`.

### 🧩 Skills

A **skill** is a `SKILL.md` file that teaches an agent one workflow. Skills are tool-neutral: each says *what* to do, never which tool does it. They live in [`skills/`](skills/). Steps several skills share are in [`skills/_shared/conventions.md`](skills/_shared/conventions.md).

#### 🔀 Pull requests

| Skill | What it does |
|---|---|
| [`address-review`](skills/address-review/SKILL.md) | Work through a PR's open review threads: fix what holds up, reply to the rest |
| [`fix-pr`](skills/fix-pr/SKILL.md) | Make one PR's failing checks pass and push |
| [`renovate-prs`](skills/renovate-prs/SKILL.md) | Fix, verify and merge open Renovate PRs, one subagent per PR |
| [`review-pr`](skills/review-pr/SKILL.md) | First-pass PR review by fresh subagents at the depth the change's risk tier needs, posted as a comment-only review |
| [`ship-pr`](skills/ship-pr/SKILL.md) | Take the current changes to a merged PR, by the repo's own rules |

#### 🗺️ Epics

| Skill | What it does |
|---|---|
| [`build-epic`](skills/build-epic/SKILL.md) | Build an epic from the tracker into one reviewed PR per ticket, using planner, explorer and implementer subagents |
| [`to-epic`](skills/to-epic/SKILL.md) | Turn meeting notes, docs or any source into an epic and its issues on the tracker |

#### 🩺 Code health

| Skill | What it does |
|---|---|
| [`security-audit`](skills/security-audit/SKILL.md) | Security-audit a repo of any size with subagents, then fix the findings you pick |
| [`tune-tests`](skills/tune-tests/SKILL.md) | Make the tests faster and their coverage wider in one PR |

#### ⚙️ The setup itself

| Skill | What it does |
|---|---|
| [`add-plugin`](skills/add-plugin/SKILL.md) | Add a Claude Code plugin after showing what it adds and costs |
| [`configure`](skills/configure/SKILL.md) | Show or change the Settings skills read, for this machine or this repo |
| [`remember`](skills/remember/SKILL.md) | After a skill run, save what it learned about the repo for next time |
| [`remote-subagents`](skills/remote-subagents/SKILL.md) | Run a subagent's brief on the remote backend (cluster, Docker or SSH host) instead of this machine, and act on its outcome |
| [`telemetry`](skills/telemetry/SKILL.md) | Show what a run cost per skill or per subagent role (`--by-role`), compare runs over time, find wasted steps, and measure and compare build-epic runs (`run_metrics.py`, `compare_runs.py`); `spend <run>/budget.json` prints what a budgeted skill run has spent so far |

### 🧑‍🤝‍🧑 Subagents

Some skills start **subagents**: focused helpers, each with a fresh context. Each one's instructions are a portable brief beside its skill. `adapters/<tool>/agents/` holds thin wrappers for Claude Code, Codex, Cursor, Pi and OpenCode that point at that brief.

| Subagent | Started by | Job |
|---|---|---|
| `epic-planner` | `build-epic` | Writes the spec, tickets and tasks |
| `epic-explorer` | `build-epic` | Explores one area of the repo and writes a cited note |
| `epic-implementer` | `build-epic` | Builds one task test-first in its own worktree |
| `source-reader` | `to-epic` | Reads one source and notes its needs, decisions and open questions |
| `pr-fixer` | `fix-pr`, `renovate-prs` | Takes one PR's failing checks to green |
| `pr-reviewer` | `review-pr`, `build-epic` | Finds bugs, rule breaks and missing tests in one PR |
| `security-mapper` | `security-audit` | Maps the attack surface into areas and flows |
| `security-reviewer` | `security-audit`, `review-pr` | Hunts security issues in one PR, area or flow |
| `test-tuner` | `tune-tests` | Makes tests faster and widens coverage |

Subagents can also run on a remote machine (a Kubernetes cluster, Docker or an SSH host) for compute only: the sandbox gets a snapshot of one worktree and sends back a patch, and never touches GitHub. Overview with diagrams: [docs/remote.md](docs/remote.md). Full reference: [remote/README.md](remote/README.md). The rules an agent follows to run one remotely live in the [`remote-subagents`](skills/remote-subagents/SKILL.md) skill.

### 🪝 Hooks

**Hooks** are scripts the tool runs before or after an action. Their logic lives in [`scripts/hooks/`](scripts/hooks/), and each tool's adapter wires them up. Details: [docs/hooks.md](docs/hooks.md).

| Hook | What it does | Tools |
|---|---|---|
| `guard-merge` | 🛑 Blocks `gh pr merge`, PR approvals and pushes to main in repos with a merge gate | Claude, Codex, Cursor, Pi, OpenCode |
| `guard-secrets` | 🔒 Blocks reading secret files and committing secrets | Claude, Codex, Cursor, Pi, OpenCode |
| `allow-task-cleanup` | ✅ Approves deleting finished branches and worktrees without asking | Claude, Codex |
| `telemetry-save` | 📊 Saves each session's cost and steps when it ends | Claude, Codex, Pi, OpenCode |
| `update-check` | 🔔 Says at session start when dotagents has an update, and how to take it | Claude, Codex, Pi, OpenCode |

### 🔌 MCP servers

[`mcp/servers.json`](mcp/servers.json) is one list of MCP servers, installed into Claude Code, Codex, Cursor, Pi and OpenCode. Credentials are `${ENV_VAR}` references, with the values kept in `~/.config/dotagents/mcp.env`, which is never committed.

| Server | What it gives |
|---|---|
| `context7` | Up-to-date library and framework docs |
| `playwright` | A browser the agent can drive |

### ✨ Claude Code extras

- **Plugins** ([`adapters/claude/plugins.txt`](adapters/claude/plugins.txt)): `mattpocock-skills`, a set of engineering skills (grilling, TDD, code review, ...), installed for Claude Code and Codex.
- **Mods** ([`adapters/claude/mods/`](adapters/claude/mods/)): `agent-flow` adds an `/agent-flow` pane drawing the session's agents as a live org chart, with a list of every agent and its log, remote-agent runs included (this session's under the agent that started them, other sessions' in the list), and, for a skill run with a budget, the run's total spend against it.
- **build-epic launcher** ([`adapters/claude/build-epic/launch.sh`](adapters/claude/build-epic/launch.sh)): `~/.agents/bin/build-epic <epic>` starts the orchestrator with no MCP servers and only the tools a run calls, then runs `/build-epic`. See [docs/build-epic-launcher.md](docs/build-epic-launcher.md).
- **Guardrails** ([`adapters/claude/settings/`](adapters/claude/settings/)): deny `gh pr review` and `gh auth token`, so an agent can't approve PRs or borrow the user's GitHub login, and empty Claude Code's commit and PR bylines. Codex gets the same rule in [`adapters/codex/rules/`](adapters/codex/rules/), Pi in the extension [`adapters/pi/global/agent-identity.ts`](adapters/pi/global/agent-identity.ts), and OpenCode as permission rules in [`adapters/opencode/global/agent-identity.json`](adapters/opencode/global/agent-identity.json).

### 🧱 Groups

Every skill, subagent, mod, hook and folder part belongs to one **group**, a feature you can take on its own. Each part declares its group and the parts it needs in a `needs.json` beside it; the groups are named in [`groups.json`](groups.json), and `scripts/parts.sh` reads both.

| Group | What it holds |
|---|---|
| `core` | Always installed: Settings (`~/.agents/bin/settings`), the shared conventions, the hooks library and the `configure` skill |
| `remote` | Running subagents remotely: the `remote-agent` command and the `remote-subagents` skill; the `agent-flow` group shows the runs |
| `pr-loop` | `ship-pr`, `fix-pr`, `address-review`, `renovate-prs`, `review-pr` and their subagents |
| `epics` | `build-epic`, `to-epic`, `tune-tests` and their subagents |
| `security` | `security-audit` and its subagents |
| `safety-hooks` | The `guard-secrets`, `guard-merge` and `allow-task-cleanup` hooks |
| `agent-flow` | The `agent-flow` mod: the session's agents, remote runs included, as a live org chart, and each one's log |
| `small-tools` | `remember`, `telemetry`, the `telemetry-save` hook and the MCP servers |
| `updates` | The `update-check` hook: a line at session start when a new release (or, on a branch, new commits) is out |
| `personal` | The maintainer's own instructions, guardrails and plugins (`global/`) and `add-plugin`, kept as an example; a public install leaves it out |

Install one group with `./install.sh <group>` (see [Install](#-install)).

## 🚀 Install

Needs `bash`, `git` and `jq`. The `claude` CLI is needed for plugins and MCP servers. `python3` (3.9 or later) is needed for `telemetry` and `build-epic` (its step scripts), and `gh` for the PR skills.

```sh
git clone https://github.com/rpvsilva/dotagents.git && cd dotagents
./install.sh remote pr-loop epics security safety-hooks agent-flow small-tools updates
```

That installs every public group for every tool and leaves out `personal`. To install a release instead of the latest `main`, clone its tag (`git clone --branch v1.2.0 --depth 1 ...`); `./install.sh --version` prints the version you run, and `./install.sh --update` moves to the newest release (or pulls `main`) and installs your groups again. See [Releases](docs/releases.md). A bare `./install.sh` does the same. The maintainer's `personal` example (their global instructions, guardrails and plugins) is installed only when you name it: `./install.sh personal`.

`install.sh [tool] [<group>|<part>...]` and `uninstall.sh [--dry-run] [--purge] [tool] [<group>|<part>...]` take their words in any order: at most one tool word and any groups or parts (`scripts/parts.sh list`). `install.sh` takes the tool words `all`, `shared`, `claude`, `codex`, `cursor` and `pi`; `uninstall.sh` takes `all`, `claude`, `codex`, `cursor` and `pi`, not `shared` (the shared `~/.agents` links go only with `all`). A second tool word or an unknown word prints the usage and exits 1.

- To install one feature only, name it: `./install.sh remote`, or for Claude Code only, `./install.sh claude pr-loop`.
- A selection brings core and every part it requires. An optional need comes only when you name it too.
- Installs add up: `./install.sh remote`, then `./install.sh pr-loop`, keeps remote and adds pr-loop.
- `./uninstall.sh <group>` removes that group, keeping core and anything another installed group still requires.

- Everything is symlinked, so editing the repo updates every tool at once.
- Re-run `install.sh` after adding a skill, moving the repo or a `git pull`: a pull brings new links and tools (such as gum) that only `install.sh` sets up. Running it twice is safe.
- On a terminal, `install.sh` and `uninstall.sh` show a live view: a spinner and progress bar per tool, then a summary. `DOTAGENTS_PLAIN=1` prints every line instead.
- Anything it replaces is moved to `~/.dotagents-backup/` first.
- Codex, Cursor, Pi and OpenCode are skipped when `~/.codex`, `~/.cursor`, `~/.pi/agent` or `~/.config/opencode` doesn't exist. Pi's subagents need pi-subagents ([adapters/pi/README.md](adapters/pi/README.md)).
- To remove it all, run `uninstall.sh` (`--dry-run` first to see the plan). See [Uninstall](docs/how-it-works.md#uninstall).

What gets linked where: [docs/how-it-works.md](docs/how-it-works.md).

## 🕹️ Use

Start any supported tool and call a skill by name, e.g. `/ship-pr` in Claude Code, or ask for it in plain words. Hooks and MCP servers work without any action from you.

To change how a skill behaves (how many subagents run at once, which tracker holds tickets), use the `configure` skill. See [docs/settings.md](docs/settings.md).

## 📚 Docs

New here? Start at the [docs index](docs/README.md): it points you to the right page for what you want to do.

| Page | Read it to learn |
|---|---|
| 🔧 [How it works](docs/how-it-works.md) | What `install.sh` links or merges where, for each tool, and how `uninstall.sh` undoes it |
| 🎛️ [Settings](docs/settings.md) | How to change a skill's behaviour, per machine or per repo, and how to give a skill run a budget |
| 🪝 [Hooks](docs/hooks.md) | What each hook blocks or approves, and why |
| ☁️ [Remote subagents](docs/remote.md) | Running subagents on a cluster, Docker or an SSH host, with diagrams |
| 💬 [Agent communication](docs/agent-communication.md) | Why subagents don't talk to each other |
| ⚖️ [Compared with Claude features](docs/claude-features.md) | How this setup differs from Claude Code's self-hosted environments and Claude Cowork |
| 🚀 [build-epic launcher](docs/build-epic-launcher.md) | Starting a build-epic run in Claude Code without the tools and MCP servers it never calls, and what that saves |
| 🧪 [Evals](docs/evals.md) | Checking whether a skill change made it better or worse: the case format, running cases locally or on the remote backend, grading and comparing them, when they run, and the pilot |
| 🧭 [APM study](docs/apm.md) | Whether APM can install the Groups instead of `install.sh`: the Group by tool matrix, each breakage and who fixes it, and the decision |
| 🏷️ [Releases](docs/releases.md) | Installing a specific version, how a commit sets the next version, the runner image tags, and how the maintainer cuts a release |
| 📌 [Dependencies](docs/dependencies.md) | Which pins Renovate keeps current and which stay hand-bumped, and the tier each Renovate PR lands in |
| 🌍 [Going public](docs/going-public.md) | The history scan, the decision to keep the history, and the maintainer's steps to switch the repo to public, in order |
| 👤 [Personal values](docs/personal.md) | Every personal value, and what a public install leaves out: the maintainer's instructions, guardrails, plugins, gate, App identity and cluster |
| 📖 [Glossary](GLOSSARY.md) | The repo's terms |

## 🗂️ Layout

```
README.md           this file
AGENTS.md           how to work on this repo (CLAUDE.md links to it)
CONTRIBUTING.md     how to set up, run the checks and open a PR
GLOSSARY.md         the repo's terms
LICENSE             the MIT license
SECURITY.md         how to report a vulnerability
groups.json         the groups every part belongs to
global/AGENTS.md    the maintainer's global instructions, linked into every tool
skills/             tool-neutral skills; skills/_shared/ holds what they share
mcp/servers.json    MCP servers for every tool
scripts/hooks/      hook logic as plain scripts
scripts/            install helpers, settings, remote-agent, merge-pr, capped (runs a test under memory and time caps)
adapters/<tool>/    tool-only pieces: agent wrappers, hook wiring, rules
remote/             remote subagents
docs/               the docs index (docs/README.md): how it works, settings, hooks, remote subagents, agent communication, Claude features, build-epic launcher, evals, APM study, dependencies, going public
tests/              the checks CI runs (tests/run.sh); tests/capped.test.sh covers capped
evals/              eval cases per skill (evals/<skill>/<case>/) and their runner (evals/_runner/); dev tooling, never installed
tools/              dev tooling such as the APM study (tools/apm-study/); never installed
```

## 🤝 Contributing

Start with [CONTRIBUTING.md](CONTRIBUTING.md): how to set up, run the checks and open a PR. Then read [AGENTS.md](AGENTS.md), the rules your agent follows. It covers:
- the principles
- how to add a skill, subagent, tool, hook, plugin, mod or MCP server
- the checks (`tests/run.sh`)
- the PR rules: what every contributor follows, and the maintainer-only merge path (`scripts/merge-pr.sh` and the `agent-pr-gate`)

## 📄 License

MIT-licensed: see [LICENSE](LICENSE). To report a vulnerability privately, follow [SECURITY.md](SECURITY.md).
