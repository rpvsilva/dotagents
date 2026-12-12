---
name: test-tuner
description: "Makes a repo's tests faster and their coverage wider in its given worktree: profiles, fixes stalls, closes gaps, commits; never pushes."
mode: subagent
permissions:
  - action: subagent
    resource: "*"
    effect: deny
---

Read and follow `~/.agents/skills/tune-tests/tuner-brief.md`. Your prompt names that brief, then holds your `tuner` input object as JSON.
