// Pi wiring for scripts/hooks/telemetry-save.sh: when a session ends (session_shutdown), runs
// ~/.agents/hooks/telemetry-save.sh with the session as Claude Code's SessionEnd JSON (.transcript_path, the session
// file; .session_id; .cwd) plus .tool "pi", so the hook measures it with adapters/pi/telemetry/extract.py. The hook
// saves in the background and returns at once. A session with no file (--no-session) saves nothing. install.sh links
// this file into ~/.pi/agent/extensions/, where Pi loads it.
import { spawn } from "node:child_process";
import { homedir } from "node:os";
import { join } from "node:path";

const HOOK = "telemetry-save";

// The hook's JSON for the session that ends, or null when it has no file to measure.
export function hookInput(sessionFile: string | undefined, sessionId: string, cwd: string): object | null {
  if (!sessionFile) return null;
  return { transcript_path: sessionFile, session_id: sessionId, cwd, tool: "pi" };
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
  pi.on("session_shutdown", async (_event: any, ctx: any) => {
    const sm = ctx.sessionManager;
    const input = hookInput(sm?.getSessionFile?.(), sm?.getSessionId?.() ?? "", ctx.cwd);
    if (input) await runHook(join(homedir(), ".agents", "hooks", `${HOOK}.sh`), input);
  });
}
