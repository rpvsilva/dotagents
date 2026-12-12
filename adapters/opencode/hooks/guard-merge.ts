// OpenCode wiring for scripts/hooks/guard-merge.sh: before every shell call, runs ~/.agents/hooks/guard-merge.sh on the
// command as Claude Code's hook JSON (.tool_input.command, and .cwd: the call's workdir, else the session's folder), and
// rejects the call when it exits 2, with its stderr as the reason. Any other exit, or a hook that cannot run, lets the
// call through, as Claude Code does. install.sh links this file into ~/.config/opencode/plugins/, where OpenCode 2
// loads it (a V2 plugin: `setup` hooks `execute.before`, and a throw rejects the call); guard-secrets.ts beside it is
// the same with another script and more tools.
import { spawn } from "node:child_process";
import { homedir } from "node:os";
import { join, resolve } from "node:path";

const HOOK = "guard-merge";

// The hook's JSON for an OpenCode tool call in folder $dir, or null when the hook has nothing to judge in it.
export function hookInput(tool: string, input: any, dir: string): object | null {
  const cwd = typeof input?.workdir === "string" && input.workdir !== "" ? resolve(dir, input.workdir) : dir;
  if (tool === "shell" && typeof input?.command === "string") return { tool_input: { command: input.command }, cwd };
  return null;
}

// Runs the hook script on JSON $input: its exit code (null when it could not run) and its stderr.
export function runHook(script: string, input: object): Promise<{ code: number | null; stderr: string }> {
  return new Promise((done) => {
    let stderr = "";
    const child = spawn(script, [], { stdio: ["pipe", "ignore", "pipe"] });
    child.stderr.on("data", (d) => (stderr += d));
    child.on("error", () => done({ code: null, stderr }));
    child.on("close", (code) => done({ code, stderr }));
    child.stdin.on("error", () => {});
    child.stdin.end(JSON.stringify(input));
  });
}

export default {
  id: `dotagents-${HOOK}`,
  async setup(ctx: any) {
    const dir: string = ctx?.location?.directory ?? process.cwd();
    await ctx.tool.hook("execute.before", async (event: any) => {
      const input = hookInput(event.tool, event.input, dir);
      if (!input) return;
      const { code, stderr } = await runHook(join(homedir(), ".agents", "hooks", `${HOOK}.sh`), input);
      if (code === 2) throw new Error(stderr.trim() || `blocked by ${HOOK}`);
    });
  },
};
