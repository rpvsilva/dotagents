# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
# The runner image for remote subagents (remote/README.md): the harnesses (Claude Code, the Codex CLI, OpenCode and Pi), git, gh and
# python3 for the `node` user. A run picks its harness (remote.harness); all four are always here (OpenCode's npm
# package picks its native binary in a postinstall script, which npm runs by default).
# It holds no credentials and no one's setup: a run sends its tokens through stdin and installs its own setup when it
# execs in. Built and published by .github/workflows/runner-image.yml; Renovate (renovate.json) bumps the pins below.
FROM node:26-trixie-slim@sha256:a74d637856659a6f5bb7e8e815a0c9c0be1901711ae0d0279c1e8a53e8d0c27e

# renovate: datasource=npm depName=@anthropic-ai/claude-code
ARG CLAUDE_CODE_VERSION=2.1.357
# renovate: datasource=npm depName=@openai/codex
ARG CODEX_VERSION=0.180.0
# renovate: datasource=npm depName=@opencode/cli
ARG OPENCODE_VERSION=2.6.7
# renovate: datasource=npm depName=@earendil-works/pi-coding-agent
ARG PI_VERSION=1.11.0

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl git jq python3 python3-pip python3-venv tini \
 && curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg \
      -o /usr/share/keyrings/githubcli-archive-keyring.gpg \
 && echo "deb [signed-by=/usr/share/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" \
      > /etc/apt/sources.list.d/github-cli.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends gh \
 && rm -rf /var/lib/apt/lists/*

RUN npm install -g "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" "@openai/codex@${CODEX_VERSION}" "@opencode/cli@${OPENCODE_VERSION}" \
      "@earendil-works/pi-coding-agent@${PI_VERSION}" \
 && npm cache clean --force

# The image pins the versions; the global install is root-owned, so updating would fail anyway.
ENV DISABLE_AUTOUPDATER=1

USER node
WORKDIR /home/node

# git authenticates to GitHub through gh, which reads $GH_TOKEN at run time; nothing is stored.
RUN git config --global credential.https://github.com.helper '!gh auth git-credential'

# tini forwards SIGTERM, so a removed sandbox stops at once; the container idles until a run execs into it.
ENTRYPOINT ["tini", "--"]
CMD ["sleep", "infinity"]
