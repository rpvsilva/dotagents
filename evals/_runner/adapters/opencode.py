"""The OpenCode adapter: `opencode run --format json` headless, the parse of its JSON event stream, and the run's own
session database for what the stream leaves out.

Event shapes are from opencode 2.5.1 runs against a stub model: one JSON object per line, each with `type` and
`sessionID`: `step_start`, `step_finish` (one per model call, `part.tokens` and `part.reason`), `tool_use` (a finished
call, `part.tool` and `part.state`), `text` (a finished text part, `part.text`) and `error` (`error.type`,
`error.message`, `error.status` for an HTTP error). The stream is the top-level session's only: a subagent runs as a
child session in the background, whose events never reach it. So the run's home's database
(~/.local/share/opencode/opencode.db) gives the rest, read-only and from the session tables only, as
adapters/opencode/telemetry/extract.py reads it: each assistant message's tokens under its model's bare id, the root
session and every session below it, and the OpenCode version that wrote the root session. Without the database, the
stream's `step_finish` tokens count under `unknown`.

A turn is a `step_finish`. A run is saved with `error: tool` when an `error` event came or no `step_finish` did (killed
or cut off), and `error: auth` when an error event's `status` is 401. OpenCode has no turn or cost cap flag: only the
runner's time cap holds it, and the turn and cost caps are checked after the run.

`--model` is a bare model id, since the results are filed under it. When the Setting `remote.base_url` is set, every run
goes through that gateway, as a remote OpenCode run does: the command sets OPENCODE_CONFIG_CONTENT to a provider named
`gateway` (that URL, the provider package `remote.gateway_api` names, its key read from GATEWAY_API_KEY) listing the
model, since OpenCode refuses a model its provider does not list, and runs `gateway/<model>`. The Setting
`remote.models` renames the model first, as remote-agent does (claude-haiku-5-5=openrouter/anthropic/claude-haiku-5.5,
for a gateway that names models with a `/`), and the tokens counted under the gateway's name go back under `--model`'s,
so pricing.json prices them. Without a gateway, OpenCode's
own providers take the id: `anthropic/<model>` for a Claude model with ANTHROPIC_API_KEY, else `openai/<model>` with
OPENAI_API_KEY. `--standalone` runs OpenCode's own server, not this machine's background service.

The throwaway home gets ~/.config/opencode before install.sh runs, which skips OpenCode without it.
"""
import json
import sqlite3
import subprocess
from pathlib import Path

from . import TRANSCRIPT

INSTALL_WORD = "opencode"
AUTH_VARS = ("GATEWAY_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY")
USES_CASE_MODEL = False
RENEW = "a new GATEWAY_API_KEY in remote.env, or the provider's key"

KINDS = ("input", "output", "cacheRead", "cacheWrite5m", "cacheWrite1h")
SETTINGS = Path(__file__).resolve().parents[3] / "scripts" / "settings.sh"
# remote.gateway_api as OpenCode's provider package, as scripts/remote-agent-sandbox.sh maps it.
PACKAGES = {"": "@opencode/ai/providers/openai-compatible", "openai-chat": "@opencode/ai/providers/openai-compatible",
            "openai-responses": "@opencode/ai/providers/openai-compatible/responses",
            "anthropic": "@opencode/ai/providers/anthropic-compatible"}


def setting(key):
    """The effective value of Setting `remote.<key>` on this machine; "" when unset or unreadable."""
    try:
        out = subprocess.run(["bash", str(SETTINGS), "get", "remote", key], capture_output=True, encoding="utf-8",
                             stdin=subprocess.DEVNULL, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def renames():
    """The Setting remote.models as {name: gateway name}; entries without "=" are skipped."""
    found = {}
    for entry in setting("models").splitlines():
        name, sep, target = entry.strip().partition("=")
        if sep and name and target:
            found[name] = target
    return found


def prepare_home(home):
    # install.sh opencode skips without ~/.config/opencode.
    (Path(home) / ".config" / "opencode").mkdir(parents=True, exist_ok=True)


def command(prompt, model, caps, work):
    # capped closes stdin, so the prompt is an argument, where a leading `-` would be read as an option.
    if prompt.lstrip().startswith("-"):
        raise ValueError("a prompt starting with '-' would be read as an option by opencode")
    run = ["opencode", "run", "--standalone", "--auto", "--format", "json"]
    url = setting("base_url")
    if not url:
        return [*run, "-m", f"{'anthropic' if model.startswith('claude-') else 'openai'}/{model}", prompt]
    package = PACKAGES.get(setting("gateway_api"))
    if package is None:
        raise ValueError(f"OpenCode does not speak remote.gateway_api '{setting('gateway_api')}'")
    if setting("gateway_api") == "anthropic":
        # remote.base_url is the URL Claude Code takes, which adds /v1/messages itself; this package adds only /messages.
        url = url.rstrip("/")
        url = url if url.endswith("/v1") else f"{url}/v1"
    name = renames().get(model, model)
    config = {"providers": {"gateway": {"name": "gateway", "env": ["GATEWAY_API_KEY"], "package": package,
                                        "settings": {"baseURL": url}, "models": {name: {"name": name}}}}}
    return ["env", f"OPENCODE_CONFIG_CONTENT={json.dumps(config, separators=(',', ':'))}",
            *run, "-m", f"gateway/{name}", prompt]


def events(path):
    """The transcript's JSON objects; a line that is not one (cut by a kill) is skipped."""
    found = []
    try:
        with open(path, "rb") as f:
            for line in f:
                try:
                    event = json.loads(line.decode("utf-8"))
                except ValueError:
                    continue
                if isinstance(event, dict):
                    found.append(event)
    except OSError:
        pass
    return found


def part(event):
    return event["part"] if isinstance(event.get("part"), dict) else {}


def count(tokens, key):
    n = tokens.get(key) if isinstance(tokens, dict) else None
    return n if isinstance(n, (int, float)) and not isinstance(n, bool) else 0


def add(found, model, tokens):
    """Adds OpenCode's `tokens` ({input, output, reasoning, cache: {read, write}}) to `found` under `model`; reasoning
    tokens are output tokens, a cache write a 5-minute one."""
    total = found.setdefault(model if isinstance(model, str) and model else "unknown", dict.fromkeys(KINDS, 0))
    cache = tokens.get("cache") if isinstance(tokens.get("cache"), dict) else {}
    total["input"] += count(tokens, "input")
    total["output"] += count(tokens, "output") + count(tokens, "reasoning")
    total["cacheRead"] += count(cache, "read")
    total["cacheWrite5m"] += count(cache, "write")


def root_session(stream):
    return next((e["sessionID"] for e in stream if isinstance(e.get("sessionID"), str)), None)


def from_db(home, root):
    """(tokensByModel, subagent sessions, version) from the run's database for session `root` and every session
    below it; None when there is no such database or session."""
    db = Path(home) / ".local" / "share" / "opencode" / "opencode.db"
    if not root or not db.is_file():
        return None
    try:
        conn = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)
        try:
            row = conn.execute("select version from session_v2 where id = ?", (root,)).fetchone()
            if not row:
                return None
            sessions, todo = [root], [root]
            while todo:
                kids = [k for (k,) in conn.execute("select id from session_v2 where parent_id = ?", (todo.pop(),))]
                sessions += kids
                todo += kids
            found = {}
            for sid in sessions:
                for (data,) in conn.execute("select data from session_message where session_id = ? and type = "
                                            "'assistant'", (sid,)):
                    try:
                        message = json.loads(data)
                    except (TypeError, ValueError):
                        continue
                    if isinstance(message, dict) and isinstance(message.get("tokens"), dict):
                        model = message.get("model") if isinstance(message.get("model"), dict) else {}
                        add(found, model.get("id"), message["tokens"])
            return found, len(sessions) - 1, row[0] if isinstance(row[0], str) else None
        finally:
            conn.close()
    except sqlite3.Error:
        return None


def answer(run_dir):
    """The run's final answer, for the judge: the text of its last text part; None without one."""
    texts = [part(e).get("text") for e in events(Path(run_dir) / TRANSCRIPT) if e.get("type") == "text"]
    return next((t for t in reversed(texts) if isinstance(t, str)), None)


def error(stream):
    """None for a run that ended well, else "auth" (an error event with HTTP status 401) or "tool"."""
    errors = [e.get("error") for e in stream if e.get("type") == "error"]
    if not errors and any(e.get("type") == "step_finish" for e in stream):
        return None
    return "auth" if any(isinstance(e, dict) and e.get("status") == 401 for e in errors) else "tool"


def parse(run_dir, home, work):
    stream = events(Path(run_dir) / TRANSCRIPT)
    steps = [part(e) for e in stream if e.get("type") == "step_finish"]
    db = from_db(home, root_session(stream))
    if db:
        tokens, spawned, version = db
        back = {target: name for name, target in renames().items()}
        renamed = {}
        for model, counts in tokens.items():
            total = renamed.setdefault(back.get(model, model), dict.fromkeys(KINDS, 0))
            for kind in KINDS:
                total[kind] += counts[kind]
        tokens = renamed
    else:
        tokens, version = {}, None
        for step in steps:
            if isinstance(step.get("tokens"), dict):
                add(tokens, None, step["tokens"])
        spawned = sum(1 for e in stream if e.get("type") == "tool_use" and part(e).get("tool") == "subagent")
    return {
        "tokens": tokens or None,
        "turns": len(steps) or None,
        "duration_s": None,
        "capped": None,
        "tool_version": version,
        "spawned_agents": spawned,
        "error": error(stream),
    }
