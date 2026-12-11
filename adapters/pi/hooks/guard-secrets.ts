// Pi wiring for scripts/hooks/guard-secrets.sh: before every bash, read, edit, write, grep, find or ls call, runs
// ~/.agents/hooks/guard-secrets.sh on the call as Claude Code's hook JSON (.tool_input.command, or the path as
// .tool_input.file_path, and .cwd), and blocks the call when it exits 2, with its stderr as the reason. Any other exit,
// or a hook that cannot run, lets the call through, as Claude Code does. install.sh links this file into
// ~/.pi/agent/extensions/, where Pi loads it; guard-merge.ts beside it is the same with another script and tools.
import { spawn } from "node:child_process";
import { homedir } from "node:os";
import { join } from "node:path";

const HOOK = "guard-secrets";
const PATH_TOOLS = ["read", "edit", "write", "grep", "find", "ls"];

// The hook's JSON for a Pi tool call, or null when the hook has nothing to judge in it.
export function hookInput(toolName: string, input: any, cwd: string): object | null {
  if (toolName === "bash" && typeof input?.command === "string") return { tool_input: { command: input.command }, cwd };
  if (PATH_TOOLS.includes(toolName) && typeof input?.path === "string") return { tool_input: { file_path: input.path }, cwd };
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
