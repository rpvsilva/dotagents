// Pi wiring for scripts/hooks/guard-merge.sh: before every bash call, runs ~/.agents/hooks/guard-merge.sh on the
// command as Claude Code's hook JSON (.tool_input.command and .cwd), and blocks the call when it exits 2, with its
// stderr as the reason. Any other exit, or a hook that cannot run, lets the call through, as Claude Code does.
// install.sh links this file into ~/.pi/agent/extensions/, where Pi loads it; guard-secrets.ts beside it is the same
// with another script and more tools.
import { spawn } from "node:child_process";
import { homedir } from "node:os";
import { join } from "node:path";

const HOOK = "guard-merge";

// The hook's JSON for a Pi tool call, or null when the hook has nothing to judge in it.
export function hookInput(toolName: string, input: any, cwd: string): object | null {
  if (toolName === "bash" && typeof input?.command === "string") return { tool_input: { command: input.command }, cwd };
  return null;
}

// Runs the hook script on JSON $input: its exit code (null when it could not run) and its stderr.
export function runHook(script: string, input: object): Promise<{ code: number | null; stderr: string }> {
  return new Promise((resolve) => {
    let stderr = "";
    const child = spawn(script, [], { stdio: ["pipe", "ignore", "pipe"] });
    child.stderr.on("data", (d) => (stderr += d));
    child.on("error", () => resolve({ code: null, stderr }));
    child.on("close", (code) => resolve({ code, stderr }));
    child.stdin.on("error", () => {});
    child.stdin.end(JSON.stringify(input));
  });
}

export default function (pi: any) {
  pi.on("tool_call", async (event: any, ctx: any) => {
    const input = hookInput(event.toolName, event.input, ctx.cwd);
    if (!input) return;
    const { code, stderr } = await runHook(join(homedir(), ".agents", "hooks", `${HOOK}.sh`), input);
    if (code === 2) return { block: true, reason: stderr.trim() || `blocked by ${HOOK}` };
  });
}
