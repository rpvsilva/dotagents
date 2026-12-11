// Pi's twin of Claude Code's settings/agent-identity.json and Codex's rules/agent-identity.rules: blocks a bash call
// with a command starting `gh pr review` (an agent never approves or reviews as its human) or `gh auth token` (it
// never borrows its human's GitHub login). Each command of the call (split on ; & | and newlines, past leading
// VAR=value words) is checked, as Claude Code checks each command of a compound one. install.sh links this file into
// ~/.pi/agent/extensions/ with the global part.
const DENIED: [string[], string][] = [
  [["gh", "pr", "review"], "an agent never reviews or approves a PR as its human"],
  [["gh", "auth", "token"], "an agent never borrows its human's GitHub login; use the GitHub App token"],
];

// The reason command line $command is denied, or null when it is allowed.
export function denied(command: string): string | null {
  for (const part of command.split(/[;&|\n()]+/)) {
    const words = part.trim().split(/\s+/).filter((w) => w !== "");
    while (words.length > 0 && /^[A-Za-z_][A-Za-z0-9_]*=/.test(words[0])) words.shift();
    for (const [prefix, reason] of DENIED) {
      if (prefix.every((w, i) => words[i] === w)) return `${prefix.join(" ")}: ${reason}`;
    }
  }
  return null;
}

export default function (pi: any) {
  pi.on("tool_call", async (event: any) => {
    if (event.toolName !== "bash" || typeof event.input?.command !== "string") return;
    const reason = denied(event.input.command);
    if (reason) return { block: true, reason };
  });
}
