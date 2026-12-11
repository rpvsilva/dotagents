---
name: epic-explorer
description: Explores one area of the repo for build-epic and writes one cited note; never edits the repo.
systemPromptMode: append
inheritProjectContext: true
inheritGlobalContext: true
inheritSkills: true
excludeTools: subagent
acceptance: {"level": "none", "reason": "the brief sets what the agent returns"}
---

Read and follow `~/.agents/skills/build-epic/explorer-brief.md`. The orchestrator's message holds the area's slug, question and starting paths, the spec path and the note's path.
