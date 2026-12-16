// Pi wiring for scripts/hooks/update-check.sh: when a session starts fresh (session_start with reason "startup" or
// "new", not a resume, fork or reload), runs ~/.agents/hooks/update-check.sh and shows its line, the .systemMessage of
// the JSON it prints, as an info notice (ctx.ui.notify): to you, not to the model. No line, or a hook that cannot
// run, shows nothing. The script answers at once from its cache and checks the remote in the background.
// install.sh links this file into ~/.pi/agent/extensions/, where Pi loads it.
import { spawn } from "node:child_process";
import { homedir } from "node:os";
import { join } from "node:path";

const HOOK = "update-check";
const FRESH = ["startup", "new"];

// The line to show from the hook's stdout, or null when it printed none.
export function notice(stdout: string): string | null {
  if (!stdout.trim()) return null;
  try {
    const m = JSON.parse(stdout).systemMessage;
    return typeof m === "string" && m.trim() ? m.trim() : null;
  } catch {
    return null;
  }
}

// Runs the hook script with a SessionStart JSON on stdin: its stdout, or "" when it could not run or failed.
export function runHook(script: string, input: object): Promise<string> {
  return new Promise((resolve) => {
    let stdout = "";
    const child = spawn(script, [], { stdio: ["pipe", "pipe", "ignore"] });
    child.stdout.on("data", (d) => (stdout += d));
    child.on("error", () => resolve(""));
    child.on("close", (code) => resolve(code === 0 ? stdout : ""));
    child.stdin.on("error", () => {});
    child.stdin.end(JSON.stringify(input));
  });
}

export default function (pi: any) {
  pi.on("session_start", async (event: any, ctx: any) => {
    if (!FRESH.includes(event?.reason) || typeof ctx?.ui?.notify !== "function") return;
    const input = { hook_event_name: "SessionStart", source: event.reason, cwd: ctx.cwd };
    const line = notice(await runHook(join(homedir(), ".agents", "hooks", `${HOOK}.sh`), input));
    if (line) ctx.ui.notify(line, "info");
  });
}
