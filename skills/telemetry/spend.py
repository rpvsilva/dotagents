#!/usr/bin/env python3
"""What a skill run has spent so far, in USD, as JSON on stdout. It writes nothing.

    spend.py <run>/budget.json
    spend.py --session-now --tool <tool> --cwd <dir> --skill <skill>

The first reads a budget record (`skills/_shared/budget.py` writes it) and adds up:
- every stretch of it, each through its tool's extractor (`adapters/<tool>/telemetry/extract.py --spend`): the
  orchestrator's tokens and every subagent's, started in the window, whole. Stretches of one session that touch or
  overlap are one window, so no turn counts twice;
- every remote run whose `run.json` has `for_run` set to the run's folder (<common git dir>/remote-agent/*/run.json),
  at its `result.json`'s cost; with none, its tokens priced from pricing.json (each harness's usage fields mapped to
  the table's kinds); with neither, it is named in `unpriced` with no amount. A run with no result.json yet is not in
  the total: `remote_running` counts those whose process is alive, and `remote_gone` those whose process is gone, which
  `unpriced` names too;
- a remote run of the record whose folder was pruned, at the figure the record kept.

Tokens of a model with no price count at the dearest priced model of the whole run (price.py), and the figure is
flagged `estimated`. A session log that is missing or an extractor that fails exits 1 naming the session: a spend that
can't be read is never printed as a lower one.

Output: spent_usd, orchestrator_usd, subagents_usd, remote_usd, estimated, unpriced ([{what, usd}], usd null when no
amount is known), tokens (false when a tool's logs hold no token counts, so zero is not "under budget"), remote
({<run>: {name, usd, basis}}, basis result, tokens, estimate or unknown), remote_running, remote_gone.

--session-now prints the extractor's `--now` report (the current session's id, start, the skill it is in and when
`--skill` last started), found as the extractor finds the current session.
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import price as pricer  # noqa: E402

ROOT = HERE.parents[1]
KINDS = pricer.TOKEN_KINDS
EARLIEST = datetime.min.replace(tzinfo=timezone.utc)


class Fail(Exception):
    pass


def extractor(tool):
    path = ROOT / "adapters" / tool / "telemetry" / "extract.py"
    if not path.is_file():
        raise Fail(f"no telemetry extractor for tool {tool!r}")
    return path


def run_extractor(tool, args, what):
    try:
        proc = subprocess.run([sys.executable, "-I", str(extractor(tool)), *args], capture_output=True,
                              encoding="utf-8", stdin=subprocess.DEVNULL)
    except OSError as error:
        raise Fail(f"{what}: cannot run the {tool} extractor: {error}")
    if proc.returncode != 0:
        lines = proc.stderr.strip().splitlines()
        raise Fail(f"{what}: the {tool} extractor exited {proc.returncode}: {lines[-1] if lines else 'no message'}")
    try:
        found = json.loads(proc.stdout)
    except ValueError:
        raise Fail(f"{what}: the {tool} extractor printed no JSON")
    if not isinstance(found, dict):
        raise Fail(f"{what}: the {tool} extractor printed no JSON object")
    return found


def moment(text, session="?"):
    try:
        found = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        raise Fail(f"session {session}: not an ISO 8601 time in the record: {text!r}")
    return found if found.tzinfo else found.replace(tzinfo=timezone.utc)


def windows(stretches):
    """{session: [(from, to)]}: each session's stretches in order, those that touch or overlap made one (to None: open)."""
    by_session = {}
    for stretch in stretches:
        by_session.setdefault(stretch["session"], []).append((stretch.get("from"), stretch.get("to")))
    merged = {}
    for session, spans in by_session.items():
        spans.sort(key=lambda s: moment(s[0], session) if s[0] else EARLIEST)
        out = []
        for start, end in spans:
            if out and (out[-1][1] is None or start is None or moment(start, session) <= moment(out[-1][1], session)):
                last_end = out[-1][1]
                keep = None if last_end is None or end is None else max(last_end, end, key=lambda t: moment(t, session))
                out[-1] = (out[-1][0], keep)
            else:
                out.append((start, end))
        merged[session] = out
    return merged


def add(into, tokens):
    for model, counts in (tokens or {}).items():
        row = into.setdefault(model, dict.fromkeys(KINDS, 0))
        for kind in KINDS:
            row[kind] += counts.get(kind) or 0


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def count(value):
    return value if number(value) else 0


def usage_tokens(usage, harness):
    """A remote run's usage fields as the table's token kinds; None when they are not a usage this harness reports."""
    if not isinstance(usage, dict):
        return None
    if harness == "codex":
        cached = count(usage.get("cached_input_tokens"))
        return {"input": max(count(usage.get("input_tokens")) - cached, 0), "output": count(usage.get("output_tokens")),
                "cacheRead": cached, "cacheWrite5m": count(usage.get("cache_write_input_tokens")),
                "cacheWrite1h": 0}
    if harness == "opencode":
        cache = usage.get("cache") if isinstance(usage.get("cache"), dict) else {}
        return {"input": count(usage.get("input")), "output": count(usage.get("output")) + count(usage.get("reasoning")),
                "cacheRead": count(cache.get("read")), "cacheWrite5m": count(cache.get("write")), "cacheWrite1h": 0}
    if harness == "pi":
        return {"input": count(usage.get("input")), "output": count(usage.get("output")),
                "cacheRead": count(usage.get("cacheRead")), "cacheWrite5m": count(usage.get("cacheWrite")),
                "cacheWrite1h": 0}
    made = usage.get("cache_creation") if isinstance(usage.get("cache_creation"), dict) else {}
    hour = count(made.get("ephemeral_1h_input_tokens"))
    five = count(made.get("ephemeral_5m_input_tokens")) if made else count(usage.get("cache_creation_input_tokens"))
    return {"input": count(usage.get("input_tokens")), "output": count(usage.get("output_tokens")),
            "cacheRead": count(usage.get("cache_read_input_tokens")), "cacheWrite5m": five, "cacheWrite1h": hour}


def read_json(path):
    try:
        found = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def common_dir(repo):
    if not repo:
        return None
    try:
        proc = subprocess.run(["git", "-C", str(repo), "rev-parse", "--git-common-dir"], capture_output=True,
                              encoding="utf-8", stdin=subprocess.DEVNULL)
    except OSError:
        return None
    out = proc.stdout.strip()
    if proc.returncode != 0 or not out:
        return None
    path = Path(out)
    return path if path.is_absolute() else Path(repo) / path


def start_of(pid):
    """The pid's start time as remote-agent wrote it (C locale, spaces squashed); "" when no ps prints one."""
    try:
        out = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, encoding="utf-8",
                             env={**os.environ, "LC_ALL": "C"}, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    return " ".join(out.split())


def alive(pid, pid_start=None):
    """Whether the run's process is still there: the same pid, and with a recorded start time the same start."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    if isinstance(pid_start, str) and pid_start.strip():
        now = start_of(pid)
        if now:
            return now == " ".join(pid_start.split())
    return True


def remote_folders(common, run_folder):
    """{run id: folder} of the remote runs started for run_folder."""
    found = {}
    if common is None:
        return found
    want = os.path.realpath(run_folder)
    for pattern in ("remote-agent/*", "worktrees/*/remote-agent/*"):
        for folder in sorted(common.glob(pattern)):
            info = read_json(folder / "run.json")
            if info and isinstance(info.get("for_run"), str) and os.path.realpath(info["for_run"]) == want:
                found.setdefault(folder.name, folder)
    return found


def spend(record, run_folder, pricing):
    tool = record.get("tool")
    cwd = record.get("cwd") or record.get("repo") or os.getcwd()
    own, agents = {}, {}
    tokens_known = True
    for session, spans in windows(record.get("stretches") or []).items():
        for start, end in spans:
            args = ["--spend", "--session", session, "--cwd", str(cwd)]
            args += ["--since", start] if start else []
            args += ["--until", end] if end else []
            found = run_extractor(tool, args, f"session {session}")
            if found.get("tokens") is False:
                tokens_known = False
            add(own, found.get("tokensByModel"))
            for agent in found.get("subagents") or []:
                add(agents, agent.get("tokensByModel"))

    remote, running, gone, gone_names, remote_tokens = {}, 0, 0, {}, {}
    recorded_estimates = []
    folders = remote_folders(common_dir(record.get("repo")), run_folder)
    for run_id, folder in folders.items():
        info = read_json(folder / "run.json") or {}
        name = info.get("name")
        result = read_json(folder / "result.json")
        if result is None:
            if alive(info.get("pid"), info.get("pid_start")):
                running += 1
            else:
                gone += 1
                gone_names[run_id] = name
            continue
        entry = {"name": result.get("name", name), "usd": None, "basis": "unknown"}
        used = usage_tokens(result.get("usage"), result.get("harness") or "claude")
        cost = result.get("total_cost_usd")
        has_tokens = used is not None and any(used.values())
        if number(cost) and (cost > 0 or not has_tokens):
            entry.update(usd=cost, basis="result")
        elif has_tokens:
            remote_tokens[run_id] = {result.get("model") or "unknown": used}
            entry["basis"] = "tokens"
        remote[run_id] = entry
    for run_id, kept in (record.get("remote") or {}).items():
        if run_id in remote or not isinstance(kept, dict):
            continue
        usd = kept.get("usd") if number(kept.get("usd")) else None
        remote[run_id] = {"name": kept.get("name"), "usd": usd, "basis": kept.get("basis") or "unknown"}
        if remote[run_id]["basis"] == "estimate" and usd is not None:
            recorded_estimates.append(run_id)

    for run_id, name in gone_names.items():
        remote.setdefault(run_id, {"name": name, "usd": None, "basis": "unknown"})

    # One set of priced models for the whole run: a group's unpriced model counts at the dearest of all of them.
    everything = [own, agents] + list(remote_tokens.values())
    priced = {m: dict.fromkeys(KINDS, 0) for tokens in everything for m in tokens if pricer.match(m, pricing)}

    def priced_group(tokens):
        return pricer.price({**priced, **tokens}, pricing)

    unpriced = []
    shares = {}
    for key, tokens in (("orchestrator", own), ("subagents", agents)):
        found = priced_group(tokens)
        shares[key] = found["usd"] or 0.0
        unpriced += found["unpriced"]
    remote_total = 0.0
    for run_id, tokens in remote_tokens.items():
        found = priced_group(tokens)
        remote[run_id]["usd"] = found["usd"]
        if found["unpriced"]:
            remote[run_id]["basis"] = "estimate"
            unpriced += found["unpriced"]
    for run_id in recorded_estimates:
        unpriced.append({"what": f"remote run {remote[run_id].get('name') or run_id}", "usd": remote[run_id]["usd"]})
    for run_id, entry in remote.items():
        if entry["usd"] is None:
            unpriced.append({"what": f"remote run {entry.get('name') or run_id}", "usd": None})
        else:
            remote_total += entry["usd"]
    # One entry per unpriced model, its amounts summed; a remote run named for itself keeps its own entry.
    models = {}
    entries = []
    for item in unpriced:
        if item["what"].startswith("remote run "):
            entries.append(item)
        elif item["what"] in models:
            models[item["what"]]["usd"] = (models[item["what"]]["usd"] or 0) + (item["usd"] or 0)
        else:
            models[item["what"]] = dict(item)
            entries.append(models[item["what"]])
    unpriced = entries
    estimated = bool(unpriced)
    out = {
        "spent_usd": round(shares["orchestrator"] + shares["subagents"] + remote_total, 6),
        "orchestrator_usd": round(shares["orchestrator"], 6),
        "subagents_usd": round(shares["subagents"], 6),
        "remote_usd": round(remote_total, 6),
        "estimated": estimated,
        "unpriced": unpriced,
        "tokens": tokens_known,
        "remote": remote,
        "remote_running": running,
        "remote_gone": gone,
    }
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("record", nargs="?", help="a run's budget.json")
    parser.add_argument("--session-now", action="store_true", help="print the current session and skill instead")
    parser.add_argument("--tool")
    parser.add_argument("--cwd")
    parser.add_argument("--skill")
    args = parser.parse_args()
    try:
        if args.session_now:
            if not args.tool:
                parser.error("--session-now needs --tool")
            extra = ["--cwd", args.cwd] if args.cwd else []
            extra += ["--skill", args.skill] if args.skill else []
            out = run_extractor(args.tool, ["--now", *extra], "current session")
        else:
            if not args.record:
                parser.error("give a budget.json, or --session-now")
            record = read_json(args.record)
            if record is None:
                raise Fail(f"{args.record}: not a budget record")
            pricing = read_json(HERE / "pricing.json")
            if pricing is None:
                raise Fail("pricing.json is missing or unreadable")
            out = spend(record, Path(args.record).resolve().parent, pricing)
    except Fail as error:
        print(f"spend: {error}", file=sys.stderr)
        return 1
    json.dump(out, sys.stdout, indent=2)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
