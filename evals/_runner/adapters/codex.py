"""The Codex adapter: `codex exec --json` headless, and the parse of its JSONL events and session log.

Auth is `CODEX_API_KEY`, passed to the codex process only (never a saved login: the home is throwaway). Without it,
when the Setting `remote.base_url` is set, every run goes through that gateway, as a remote Codex run does: the
throwaway home's ~/.codex/config.toml gets a provider named `gateway` (that URL, `wire_api = "responses"`, the key
from GATEWAY_API_KEY, which `run.py` reads from remote.env when it is not exported). Codex speaks only the Responses
API, so the gateway must serve it (LiteLLM does for any model), whatever `remote.gateway_api` names for other tools.
Codex has no turn or cost cap flag, so `run.py` checks the turns counted here and the cost against the caps after
the run.

Tokens are the last `turn.completed.usage`, the thread's running total: `input_tokens` less `cached_input_tokens` as
`input`, `cached_input_tokens` as `cacheRead`, `output_tokens` as `output` (it already holds the reasoning tokens,
`reasoning_output_tokens` being their share of it). The events name no model or version, so both come from the session
log Codex writes for the thread (`~/.codex/sessions/**/rollout-*-<thread id>.jsonl`: `turn_context.payload.model`,
`session_meta.payload.cli_version`); without it, the tokens are kept under `unknown`, which no price matches, so cost is
unknown. A subagent is a `collab_tool_call` item spawning an agent, counted once per item id. The final answer is the
last completed `agent_message` item's text. The event shape is from Codex's docs, the flag names, session log and
subagent items unverified until the first real run.
"""
import json
import os
import subprocess
from pathlib import Path

from . import TRANSCRIPT

INSTALL_WORD = "codex"
AUTH_VARS = ("CODEX_API_KEY", "GATEWAY_API_KEY")
USES_CASE_MODEL = False
RENEW = "a new CODEX_API_KEY, or a new GATEWAY_API_KEY in remote.env"
SETTINGS = Path(__file__).resolve().parents[3] / "scripts" / "settings.sh"

KINDS = ("input", "output", "cacheRead", "cacheWrite5m", "cacheWrite1h")
TURN_END = ("turn.completed", "turn.failed", "error")


def setting(key):
    """The effective value of Setting `remote.<key>` on this machine; "" when unset or unreadable."""
    try:
        out = subprocess.run(["bash", str(SETTINGS), "get", "remote", key], capture_output=True, encoding="utf-8",
                             stdin=subprocess.DEVNULL, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def gateway_config():
    """The config.toml that sends Codex through the gateway; None with CODEX_API_KEY set or no remote.base_url."""
    url = setting("base_url")
    if os.environ.get("CODEX_API_KEY") or not url:
        return None
    if any(c in url for c in '"\\\n'):
        raise ValueError("remote.base_url holds a character a TOML string cannot take as is")
    return ('model_provider = "gateway"\n\n[model_providers.gateway]\nname = "gateway"\n'
            f'base_url = "{url}"\nenv_key = "GATEWAY_API_KEY"\nwire_api = "responses"\n')


def prepare_home(home):
    # install.sh codex skips without ~/.codex (install.sh:170-174).
    codex = Path(home) / ".codex"
    codex.mkdir(parents=True, exist_ok=True)
    config = gateway_config()
    if config:
        (codex / "config.toml").write_text(config, encoding="utf-8")


def command(prompt, model, caps, work):
    # capped closes stdin, so the prompt is an argument, where a leading `-` would be read as an option.
    if prompt.lstrip().startswith("-"):
        raise ValueError("a prompt starting with '-' would be read as an option by codex")
    # workspace-write keeps a project's .agents read-only unless a rule names it (Codex's protected metadata,
    # codex-rs/protocol/src/permissions.rs), and skills write their Settings there: the run's own .agents is writable.
    agents = str(Path(work) / ".agents")
    if any(c in agents for c in '"\\\n'):
        raise ValueError("the work folder holds a character a TOML string cannot take as is")
    # No approvals: `codex exec` rejects every approval request (no human to answer), so a model asking to escalate
    # even `ls` saw its commands fail silently and flailed; with "never", a blocked command returns the sandbox's error.
    return ["codex", "exec", "--json", "--sandbox", "workspace-write", "--skip-git-repo-check",
            "-c", 'approval_policy="never"',
            # Skill descriptions shown, as install.sh codex sets them (it skips that under DOTAGENTS_SKIP_PLUGINS,
            # which every eval install sets): without them a model sees skill names alone and rarely opens the one
            # the case is about.
            "-c", "features.omit_skill_descriptions=false",
            "-c", f'sandbox_workspace_write.writable_roots=["{agents}"]', "-m", model, prompt]


def events(path):
    """The file's JSON objects; a line that is not one (cut by a kill) is skipped."""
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


def session_log(home, thread_id):
    """This thread's session log under the home's `~/.codex/sessions`, or None."""
    if not isinstance(thread_id, str) or not thread_id or any(c in thread_id for c in "/\\*?["):
        return None
    return next((Path(home) / ".codex" / "sessions").glob(f"**/rollout-*-{thread_id}.jsonl"), None)


def payload_field(log, kind, field):
    """`field` of the last `kind` entry's payload in the session log that has it."""
    return next((e["payload"][field] for e in reversed(log) if e.get("type") == kind
                 and isinstance(e.get("payload"), dict) and isinstance(e["payload"].get(field), str)), None)


def tokens(stream, model):
    """tokensByModel from the last `turn.completed`'s usage; None when no turn reported any.

    Per Codex's source (openai/codex, codex-rs at 9f04d88): `turn.completed.usage` is the thread's running total
    (`usage_from_last_total` in `exec/src/event_processor_with_jsonl_output.rs`), so summing turns would count the
    earlier ones again; and `output_tokens` is the Responses API's, which includes the reasoning tokens
    (`reasoning_output_tokens` is `output_tokens_details.reasoning_tokens`, `codex-api/src/sse/responses.rs`).
    """
    usage = next((e["usage"] for e in reversed(stream) if e.get("type") == "turn.completed"
                  and isinstance(e.get("usage"), dict)), None)
    if usage is None:
        return None

    def count(key):
        n = usage.get(key)
        return n if isinstance(n, int) and not isinstance(n, bool) else 0

    total = dict.fromkeys(KINDS, 0)
    cached = count("cached_input_tokens")
    total["input"] = max(count("input_tokens") - cached, 0)
    total["cacheRead"] = cached
    total["output"] = count("output_tokens")
    return {model or "unknown": total}


def spawned(stream):
    ids = {(e.get("item") or {}).get("id") for e in stream if str(e.get("type", "")).startswith("item.")
           and isinstance(e.get("item"), dict) and e["item"].get("type") == "collab_tool_call"
           and e["item"].get("tool", "spawn_agent") == "spawn_agent"}
    return len(ids)


def answer(run_dir):
    """The run's final answer, for the judge: the text of the last completed `agent_message` item; None without one."""
    return next((e["item"]["text"] for e in reversed(events(Path(run_dir) / TRANSCRIPT))
                 if e.get("type") == "item.completed" and isinstance(e.get("item"), dict)
                 and e["item"].get("type") == "agent_message" and isinstance(e["item"].get("text"), str)), None)


def auth_failed(stream):
    """True when an `error` or `turn.failed` event's message carries `401 Unauthorized`."""
    for e in stream:
        if e.get("type") not in ("error", "turn.failed"):
            continue
        err = e.get("error")
        for message in (e.get("message"), err.get("message") if isinstance(err, dict) else None):
            if isinstance(message, str) and "401 Unauthorized" in message:
                return True
    return False


def parse(run_dir, home, work):
    stream = events(Path(run_dir) / TRANSCRIPT)
    thread = next((e.get("thread_id") for e in stream if e.get("type") == "thread.started"), None)
    path = session_log(home, thread)
    log = events(path) if path else []
    turns = sum(1 for e in stream if e.get("type") == "turn.completed")
    # A `turn.started` after the last turn end is a turn cut off (killed, crashed), not a finished run.
    last = next((e.get("type") for e in reversed(stream) if e.get("type") in ("turn.started", *TURN_END)), None)
    return {
        "tokens": tokens(stream, payload_field(log, "turn_context", "model")),
        "turns": turns or None,
        "duration_s": None,
        "capped": None,
        "tool_version": payload_field(log, "session_meta", "cli_version"),
        "spawned_agents": spawned(stream),
        "error": None if last == "turn.completed" else "auth" if auth_failed(stream) else "tool",
    }
