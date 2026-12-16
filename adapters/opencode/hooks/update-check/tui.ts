// OpenCode wiring for scripts/hooks/update-check.sh: a TUI plugin, so it can show you a toast, which a server plugin
// cannot. When OpenCode's terminal UI starts, it runs ~/.agents/hooks/update-check.sh and shows its line, the
// .systemMessage of the JSON it prints, as an info toast: to you, not to the model. No line, or a hook that cannot run,
// shows nothing. The script answers at once from its cache and checks the remote in the background.
// install.sh links this folder into ~/.config/opencode/plugins/update-check/, where OpenCode 2 finds a TUI plugin by its
// tui.ts (adapters/opencode/README.md).
import { spawn } from "node:child_process";
import { homedir } from "node:os";
import { join } from "node:path";

const HOOK = "update-check";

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

export default {
  id: `dotagents.${HOOK}`,
  setup(context: any) {
    if (typeof context?.ui?.toast?.show !== "function") return;
    const input = { hook_event_name: "SessionStart", source: "startup", cwd: context.location?.directory ?? process.cwd() };
    runHook(join(homedir(), ".agents", "hooks", `${HOOK}.sh`), input)
      .then((out) => {
        const line = notice(out);
        if (line) context.ui.toast.show({ title: "dotagents", message: line, variant: "info", duration: 10000 });
      })
      .catch(() => {});
  },
};
