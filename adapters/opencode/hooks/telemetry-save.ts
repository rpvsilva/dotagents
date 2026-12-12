// OpenCode wiring for scripts/hooks/telemetry-save.sh: each time a top-level session's run ends
// (session.execution.succeeded, .failed or .interrupted), runs ~/.agents/hooks/telemetry-save.sh with the session as
// Claude Code's SessionEnd JSON (.transcript_path, OpenCode's database; .session_id; .cwd, the session's folder) plus
// .tool "opencode", so the hook measures it with adapters/opencode/telemetry/extract.py. A session that runs again
// is saved again, over its file; a subagent's session is measured with its root's. The hook saves in the background and
// returns at once. install.sh links this file into ~/.config/opencode/plugins/, where OpenCode 2 loads it (a V2 plugin:
// `setup` subscribes to the session events).
import { spawn } from "node:child_process";
import { homedir } from "node:os";
import { join } from "node:path";

const HOOK = "telemetry-save";
const ENDS = ["session.execution.succeeded", "session.execution.failed", "session.execution.interrupted"];

// OpenCode's database: $XDG_DATA_HOME/opencode/opencode.db, else ~/.local/share/opencode/opencode.db.
export function dbPath(env: Record<string, string | undefined>, home: string): string {
  return join(env.XDG_DATA_HOME || join(home, ".local", "share"), "opencode", "opencode.db");
}

// The hook's JSON for session $session (as ctx.session.get gives it), or null when it is a subagent's or has no id.
export function hookInput(session: any, db: string, dir: string): object | null {
  if (typeof session?.id !== "string" || session.parentID) return null;
  const cwd = typeof session.location?.directory === "string" ? session.location.directory : dir;
  return { transcript_path: db, session_id: session.id, cwd, tool: "opencode" };
}

// Runs the hook script on JSON $input: its exit code (null when it could not run) and its stderr. The script runs in its
// own process group: OpenCode kills its own group as `opencode run` exits, which would take the background save too.
export function runHook(script: string, input: object): Promise<{ code: number | null; stderr: string }> {
  return new Promise((done) => {
    let stderr = "";
    const child = spawn(script, [], { stdio: ["pipe", "ignore", "pipe"], detached: true });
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
    if (typeof ctx?.event?.subscribe !== "function" || typeof ctx?.session?.get !== "function") return;
    const dir: string = ctx.location?.directory ?? process.cwd();
    const db = dbPath(process.env, homedir());
    const controller = new AbortController();
    (async () => {
      for await (const event of ctx.event.subscribe({ signal: controller.signal })) {
        if (!ENDS.includes(event?.type) || typeof event.data?.sessionID !== "string") continue;
        try {
          const input = hookInput(await ctx.session.get({ sessionID: event.data.sessionID }), db, dir);
          if (input) await runHook(join(homedir(), ".agents", "hooks", `${HOOK}.sh`), input);
        } catch {
          // A session that cannot be read saves nothing; the next event still does.
        }
      }
    })().catch(() => {});
    return async () => controller.abort();
  },
};
