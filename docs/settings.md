# 🎛️ Settings

[← Back to the docs](README.md)

> **TL;DR** Want a skill to behave differently? Don't edit the skill. Tell the `configure` skill what you want ("use 2 agents in this repo") and it changes the right Setting.

A **Setting** is a named value, with a default, that a skill reads and acts on. How many subagents run at once? Which tracker holds tickets? Those are Settings.

## 🗣️ The easy way: just ask

Use the `configure` skill and say it in plain words:

- "use 2 agents in this repo"
- "disable remote"

It shows you the change before making it. A repo-level change ships as a PR.

## ⌨️ The direct way

```sh
~/.agents/bin/settings list                          # every installed part's Settings, values and Levels
~/.agents/bin/settings get build-epic max_parallel
~/.agents/bin/settings set shared max_parallel 2 --machine
~/.agents/bin/settings unset build-epic max_parallel --repo
~/.agents/bin/settings check                         # validate both files
```

- `list` shows only installed parts: `shared`, each skill linked as `~/.agents/skills/<skill>`, and `remote` when `~/.agents/bin/remote-agent` is linked. Before any install (no `~/.agents/skills` yet), it shows every part.
- A value saved for a part that isn't installed is kept. `get`, `set`, `unset` and `check` still accept it. It just isn't listed.
- **A bad value fails loudly**, naming the file and key. It never quietly falls back to the default.

Full usage is at the top of [`scripts/settings.sh`](../scripts/settings.sh).

<a id="where-values-live-levels"></a>

## 🪜 Where values live (Levels)

A value can come from four **Levels**. The strongest wins:

| Level | Where | Applies to |
|---|---|---|
| 💪 flag | the key's `env` variable, or a flag like `--parallel N` | one run |
| 📁 repo | `.agents/settings.json` at the repo root, committed | everyone working in that repo |
| 💻 machine | `~/.config/dotagents/settings.json` | you, in every repo |
| 📄 default | the Declaration | everyone |

Within one Level, a skill's own entry beats a shared one:

```json
{ "max_parallel": 4, "build-epic": { "max_parallel": 2 } }
```

Here `build-epic` runs 2 subagents at once, and every other skill runs 4.

> 💡 Real example: this repo sets two values at the repo Level, in its own [`.agents/settings.json`](../.agents/settings.json). `build-epic`'s `merge_command` is `scripts/merge-pr.sh {pr}`, so ticket PRs merge through the gate. Its `identity_command` is `scripts/gh-app-token.sh`, so every `gh` call acts as the App.

## 📜 Where they're declared

Each skill lists the Settings it reads in `skills/<skill>/settings.json`, called its **Declaration**. Each key has a kind, a default and a meaning:

```json
{
  "auto_save": { "kind": "bool", "default": true, "meaning": "Save each Claude Code, Pi or OpenCode session's run as JSON in ~/.agents/telemetry/ when the session ends." }
}
```

- **Kinds:** `int` (with optional `min`/`max`), `number` (a decimal such as `2.5`, with optional `min`/`max`, both inclusive, and `over`, an exclusive lower bound), `bool`, `string`, `enum` (with `choices`) and `list`.
- **Shared keys** that several skills read (`max_parallel`, `tracker`, `byline`, `budget_usd`, `budget_warn`) live once in [`skills/_shared/settings.json`](../skills/_shared/settings.json). A skill opts in with `{"shared": true}` and never redeclares the key.
- **The remote backend's Settings** are in [`remote/settings.json`](../remote/settings.json).

If no skill declares a Setting, it doesn't exist.

## 💵 A run's budget

Two shared keys, read by `build-epic`, `security-audit`, `renovate-prs`, `tune-tests`, `review-pr`, `to-epic` and `fix-pr`:

- `budget_usd`: what one run may spend, in USD (`25`, `2.5`). Unset by default: no budget.
- `budget_warn`: the fraction of the budget at which the run warns. Default `0.9`; over 0 and at most 1.

Both are the `number` kind. A skill that reads them links the shared [Budget](../skills/_shared/conventions.md#budget) section and optionally uses `telemetry`, which measures the spend (`spend <run>/budget.json`). `address-review` and `ship-pr` have no budget of their own: inside a budgeted run of another skill they are counted in it, on their own they are not budgeted.

A budget is enforced on Claude Code, Codex, Pi and OpenCode. Cursor's logs hold no token counts, so a run there with a budget set says it can't be enforced and goes on. `configure` uses the same key names. `list` shows both keys for each of the seven skills, here for `review-pr` (key, value, Level, meaning; a tab between the columns):

```
review-pr.budget_usd		default	What one run of a skill may spend, in USD (`25`, `2.5`), unless --budget <usd> says otherwise; unset: no budget, nothing is checked. (a number over 0)
review-pr.budget_warn	0.9	default	The fraction of the budget at which a run warns once and starts no new work (0.9 is 90%). (a number over 0 and at most 1)
```

The skill's `--budget <usd>` is a run's spend. The `--budget-usd` of the [evals](evals.md) runner caps an eval invocation, a different thing.

For one skill:

```sh
~/.agents/bin/settings set review-pr budget_usd 2.5 --repo
```

For all seven, on this machine:

```sh
~/.agents/bin/settings set shared budget_usd 25 --machine
```

A skill's own entry beats the shared one, so `review-pr` above keeps 2.5. For one run, pass `--budget <usd>` to the skill, or export `DOTAGENTS_BUDGET_USD` (and `DOTAGENTS_BUDGET_WARN`). An exported variable applies to every skill that reads it, not one.

A run warns once, at `budget_warn` of the budget: one line with the spend, the budget and the percentage. After it nothing new starts, and what is running finishes. At the budget it stops, without asking you, and its report names the stop reason `budget`, the final spend, what is done and what is left. No subagent is killed mid-turn, so the final spend can pass the budget slightly.

To resume a `build-epic` run, run it again on the same epic with a higher budget (`/build-epic <same epic> --budget <more>`): finished work is not redone, and the run can warn once more at the new warning point. At the same or a lower budget it prints the stop and changes nothing.

> ⚠️ Where a budget can't be enforced (Cursor, or `telemetry` not installed), the run says so at its start and goes on.

## 🚫 What's not a Setting

- **Secrets** (tokens, keys) are never Settings. They stay in `~/.config/dotagents/*.env`, each written by its own command.
- **Lessons** (what a skill had to learn the hard way about one repo) go in that repo's `.agents/<skill>-notes.md`, written by the `remember` skill.
