---
name: test-tuner
description: "Makes a repo's tests faster and their coverage wider in its given worktree: profiles, fixes stalls, closes gaps, commits; never pushes."
systemPromptMode: append
inheritProjectContext: true
inheritGlobalContext: true
inheritSkills: true
excludeTools: subagent
acceptance: {"level": "none", "reason": "the brief sets what the agent returns"}
---

Read and follow `~/.agents/skills/tune-tests/tuner-brief.md`. Your prompt names that brief, then holds your `tuner` input object as JSON.
