"""The Pi adapter: `pi -p --mode json` headless, and the parse of its JSON event stream.

Event shapes are from pi 1.9.1 runs against a stub model: one JSON object per line, `message_end` closing each message
(`message.role` user, assistant or toolResult). An assistant message is one turn; its `usage` gives the tokens, under
its `model` (a bare id, so pricing.json prices it). A `subagent` tool result (pi-subagents) holds each child's
`details.results[].usage` and `model` (`provider/id`), counted under the bare id. Pi exits 0 even when every model call
failed, so an error is read from the events: the last assistant message stopping on `error` or `aborted`, a failed
`auto_retry_end`, an aborted `agent_settled`, or no `agent_settled` at all (killed or crashed); `auth` when an error
message names HTTP 401. Pi has no turn or cost cap flag: only the runner's time cap holds it, and the turn and cost
caps are checked after the run. The events name no Pi version, so `tool_version` is None.

`--model` is a bare model id, since the results are filed under it. When the Setting `remote.base_url` is set, every run
goes through that gateway, as a remote Pi run does: the throwaway home gets a provider named `gateway` in
~/.pi/agent/models.json (that URL, the API `remote.gateway_api` names, the key from GATEWAY_API_KEY), and the command
passes `--provider gateway`, under which Pi takes an id the provider does not list. Without it, Pi's own providers
resolve the id: a Claude model with ANTHROPIC_API_KEY, an OpenAI one with OPENAI_API_KEY.

The throwaway home also gets, before install.sh runs:
- that `gateway` provider, as above;
- this machine's pi-subagents (~/.pi/agent/npm, listed in the home's settings.json) when it is installed here, so the
  case's subagents run as they do in a real session; without it, a skill falls back to working alone.
"""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import TRANSCRIPT

INSTALL_WORD = "pi"
AUTH_VARS = ("GATEWAY_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY")
USES_CASE_MODEL = False
RENEW = "a new GATEWAY_API_KEY in remote.env, or the provider's key"

KINDS = ("input", "output", "cacheRead", "cacheWrite5m", "cacheWrite1h")
SETTINGS = Path(__file__).resolve().parents[3] / "scripts" / "settings.sh"
# remote.gateway_api as Pi's provider `api`, as scripts/remote-agent-sandbox.sh maps it.
APIS = {"": "openai-completions", "openai-chat": "openai-completions", "openai-responses": "openai-responses",
        "anthropic": "anthropic-messages"}
PACKAGE = re.compile(r"^npm:pi-subagents(@|$)")


def setting(key):
    """The effective value of Setting `remote.<key>` on this machine; "" when unset or unreadable."""
    try:
        out = subprocess.run(["bash", str(SETTINGS), "get", "remote", key], capture_output=True, encoding="utf-8",
                             stdin=subprocess.DEVNULL, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def gateway():
    """The `gateway` provider for models.json from the remote Settings; None without remote.base_url."""
    url = setting("base_url")
    if not url:
        return None
    api = APIS.get(setting("gateway_api"))
    if api is None:
        raise ValueError(f"Pi does not speak remote.gateway_api '{setting('gateway_api')}'")
    model = setting("model") or "default"
    return {"name": "gateway", "baseUrl": url, "api": api, "apiKey": "$GATEWAY_API_KEY", "models": [{"id": model}]}


def subagents_package(source):
    """The pi-subagents entry of Pi's settings.json in `source`; None when it lists none."""
    try:
        packages = json.loads((source / "settings.json").read_text(encoding="utf-8")).get("packages")
    except (OSError, ValueError, AttributeError):
        return None
    for p in packages if isinstance(packages, list) else []:
        name = p.get("source") if isinstance(p, dict) else p
        if isinstance(name, str) and PACKAGE.match(name):
            return p
    return None


def prepare_home(home):
    agent = Path(home) / ".pi" / "agent"
    agent.mkdir(parents=True, exist_ok=True)
    provider = gateway()
    if provider:
        (agent / "models.json").write_text(json.dumps({"providers": {"gateway": provider}}, indent=2) + "\n",
                                           encoding="utf-8")
    source = Path(os.path.expanduser("~")) / ".pi" / "agent"
    package = subagents_package(source)
    if package is not None and (source / "npm" / "node_modules" / "pi-subagents").is_dir():
        shutil.copytree(source / "npm", agent / "npm", symlinks=True, dirs_exist_ok=True)
        (agent / "settings.json").write_text(json.dumps({"packages": [package]}, indent=2) + "\n", encoding="utf-8")


def command(prompt, model, caps, work):
    # capped closes stdin, so the prompt is an argument, where a leading `-` would be read as an option.
    if prompt.lstrip().startswith("-"):
        raise ValueError("a prompt starting with '-' would be read as an option by pi")
    provider = ["--provider", "gateway"] if setting("base_url") else []
    return ["pi", "-p", "--mode", "json", *provider, "--model", model, prompt]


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


def messages(stream, role):
    """The `message` of each `message_end` event of this role, in order."""
    return [e["message"] for e in stream if e.get("type") == "message_end" and isinstance(e.get("message"), dict)
            and e["message"].get("role") == role]


def count(usage, key):
    n = usage.get(key) if isinstance(usage, dict) else None
    return n if isinstance(n, int) and not isinstance(n, bool) else 0


def add(tokens, model, usage):
    total = tokens.setdefault(model if isinstance(model, str) and model else "unknown", dict.fromkeys(KINDS, 0))
    for kind, key in (("input", "input"), ("output", "output"), ("cacheRead", "cacheRead"), ("cacheWrite5m", "cacheWrite")):
        total[kind] += count(usage, key)


def child_results(message):
    """A `subagent` tool result's per-child results (pi-subagents' details.results); [] when it has none."""
    details = message.get("details")
    results = details.get("results") if isinstance(details, dict) else None
    return [r for r in results if isinstance(r, dict)] if isinstance(results, list) else []


def tokens(stream):
    """tokensByModel over the run's assistant messages and its subagents' results; None when nothing reported usage."""
    found = {}
    for message in messages(stream, "assistant"):
        if isinstance(message.get("usage"), dict):
            add(found, message.get("model"), message["usage"])
    for message in messages(stream, "toolResult"):
        if message.get("toolName") == "subagent":
            for r in child_results(message):
                if isinstance(r.get("usage"), dict):
                    model = r.get("model")
                    add(found, model.split("/", 1)[-1] if isinstance(model, str) else None, r["usage"])
    return found or None


def spawned(stream):
    """Subagents started: each child a `subagent` result names, else one per `subagent` call."""
    results = {m.get("toolCallId"): len(child_results(m)) for m in messages(stream, "toolResult")
               if m.get("toolName") == "subagent"}
    n = 0
    for message in messages(stream, "assistant"):
        content = message.get("content")
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "toolCall" and block.get("name") == "subagent":
                n += results.get(block.get("id")) or 1
    return n


def text(message):
    content = message.get("content")
    parts = [p["text"] for p in content if isinstance(p, dict) and p.get("type") == "text"
             and isinstance(p.get("text"), str)] if isinstance(content, list) else []
    return "".join(parts) if parts else None


def answer(run_dir):
    """The run's final answer, for the judge: the text of the last assistant message holding any; None without one."""
    return next((t for t in (text(m) for m in reversed(messages(events(Path(run_dir) / TRANSCRIPT), "assistant")))
                 if t is not None), None)


def error(stream):
    """None for a run that ended well, else "auth" (an error naming HTTP 401) or "tool"."""
    replies = messages(stream, "assistant")
    settled = next((e for e in reversed(stream) if e.get("type") == "agent_settled"), None)
    retry = next((e for e in reversed(stream) if e.get("type") == "auto_retry_end"), None)
    last = replies[-1] if replies else {}
    ok = (settled is not None and settled.get("aborted") is not True and replies
          and last.get("stopReason") not in ("error", "aborted")
          and not (retry is not None and retry.get("success") is False and last.get("stopReason") == "error"))
    if ok:
        return None
    errors = [m.get("errorMessage") for m in replies] + [retry.get("finalError") if retry else None]
    return "auth" if any(isinstance(e, str) and re.search(r"\b401\b", e) for e in errors) else "tool"


def parse(run_dir, home, work):
    stream = events(Path(run_dir) / TRANSCRIPT)
    turns = sum(1 for m in messages(stream, "assistant") if m.get("stopReason") != "error")
    return {
        "tokens": tokens(stream),
        "turns": turns or None,
        "duration_s": None,
        "capped": None,
        "tool_version": None,
        "spawned_agents": spawned(stream),
        "error": error(stream),
    }
